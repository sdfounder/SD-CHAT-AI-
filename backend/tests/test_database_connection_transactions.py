"""Tests unitaires et d'intégration hors-ligne pour DatabaseConnectionManager.connect()."""

import threading
from unittest.mock import patch

import pg8000.exceptions
import pytest
from fastapi import HTTPException

from app.database.connection import (
    DatabaseConnectionManager,
    NestedTransactionError,
    TransactionCommitError,
)
from app.schemas.admin_schemas import AssignRoleRequest
from app.services.admin_service import AdminService


def _assert_lock_released(mgr: DatabaseConnectionManager) -> None:
    """Vérifie depuis un autre thread que le verrou RLock est bien libéré."""
    acquired = False

    def _try_acquire():
        nonlocal acquired
        acquired = mgr._lock.acquire(blocking=False)
        if acquired:
            mgr._lock.release()

    t = threading.Thread(target=_try_acquire)
    t.start()
    t.join(timeout=2)
    assert acquired is True, "Le verrou _lock est resté bloqué après sortie de connect()"


class _FakePgConnection:
    """Connexion PostgreSQL simulée enregistrant les commandes SQL et le cycle de vie."""

    def __init__(self, fail_on=None):
        self.commands = []
        self.closed = False
        self.fail_on = dict(fail_on or {})

    def run(self, sql: str, **params):
        normalized = " ".join(sql.split())
        self.commands.append((normalized, params))
        for pattern, exc in self.fail_on.items():
            if pattern in normalized:
                raise exc
        return []

    def close(self):
        self.closed = True


def _make_manager(fail_on=None) -> tuple[DatabaseConnectionManager, list[_FakePgConnection]]:
    mgr = DatabaseConnectionManager()
    created: list[_FakePgConnection] = []

    def _fake_create():
        conn = _FakePgConnection(fail_on=fail_on)
        created.append(conn)
        return conn

    mgr._create_connection = _fake_create
    return mgr, created


def test_begin_and_commit_success():
    """1 & 2. BEGIN et COMMIT réussis avec réutilisation propre de la connexion."""
    mgr, created = _make_manager()

    with mgr.connect() as conn:
        conn.run("SELECT 1")

    assert len(created) == 1
    sqls = [cmd for cmd, _ in created[0].commands]
    assert sqls == ["BEGIN", "SELECT 1", "COMMIT"]
    assert created[0].closed is False
    assert mgr._conn is created[0]
    assert mgr._depth == 0


def test_commit_failure_server_confirmed_closes_resets_and_raises():
    """3, 4, 11, 12. Échec COMMIT côté serveur : ferme, réinitialise _conn et propage TransactionCommitError."""
    mgr, created = _make_manager(
        fail_on={"COMMIT": pg8000.exceptions.DatabaseError("constraint violation")}
    )

    with pytest.raises(TransactionCommitError) as exc_info:
        with mgr.connect() as conn:
            conn.run("UPDATE public.profiles SET role = 'admin'")

    assert exc_info.value.outcome_unknown is False
    assert "non validée" in str(exc_info.value).lower()
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0


def test_commit_failure_network_loss_marks_outcome_unknown():
    """3 & 4. Échec COMMIT par perte réseau : distingue résultat indéterminé, ferme et réinitialise."""
    mgr, created = _make_manager(
        fail_on={"COMMIT": OSError(104, "Connection reset by peer")}
    )

    with pytest.raises(TransactionCommitError) as exc_info:
        with mgr.connect() as conn:
            conn.run("UPDATE public.profiles SET role = 'admin'")

    assert exc_info.value.outcome_unknown is True
    assert "indéterminé" in str(exc_info.value).lower()
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0


def test_http_exception_rollback_failure_closes_conn_and_preserves_http_exception():
    """5 & 6. Si ROLLBACK échoue après HTTPException, ferme _conn et conserve HTTPException."""
    mgr, created = _make_manager(
        fail_on={"ROLLBACK": RuntimeError("socket closed during rollback")}
    )

    with pytest.raises(HTTPException) as exc_info:
        with mgr.connect() as conn:
            conn.run("SELECT 1")
            raise HTTPException(status_code=403, detail="Accès refusé")

    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Accès refusé"
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0


def test_nested_transaction_success_uses_savepoint_and_single_root_commit():
    """7 & 10. Transaction imbriquée réussie : SAVEPOINT/RELEASE et COMMIT unique à la racine."""
    mgr, created = _make_manager()

    with mgr.connect() as outer:
        outer.run("INSERT INTO t1 VALUES (1)")
        with mgr.connect() as inner:
            inner.run("INSERT INTO t2 VALUES (2)")
        # Aucun COMMIT ne doit avoir eu lieu avant la sortie racine
        assert [cmd for cmd, _ in created[0].commands].count("COMMIT") == 0
        outer.run("INSERT INTO t1 VALUES (3)")

    sqls = [cmd for cmd, _ in created[0].commands]
    assert sqls == [
        "BEGIN",
        "INSERT INTO t1 VALUES (1)",
        "SAVEPOINT sd_sp_1",
        "INSERT INTO t2 VALUES (2)",
        "RELEASE SAVEPOINT sd_sp_1",
        "INSERT INTO t1 VALUES (3)",
        "COMMIT",
    ]
    assert mgr._depth == 0
    assert created[0].closed is False


def test_nested_transaction_unhandled_failure_rolls_back_all():
    """8 & 10 & 12. Échec non intercepté d'un bloc imbriqué : rollback savepoint + rollback racine."""
    mgr, created = _make_manager()

    with pytest.raises(RuntimeError, match="boom"):
        with mgr.connect() as outer:
            outer.run("UPDATE t1 SET x = 1")
            with mgr.connect() as inner:
                inner.run("UPDATE t2 SET y = 2")
                raise RuntimeError("boom")

    sqls = [cmd for cmd, _ in created[0].commands]
    assert "COMMIT" not in sqls
    assert sqls == [
        "BEGIN",
        "UPDATE t1 SET x = 1",
        "SAVEPOINT sd_sp_1",
        "UPDATE t2 SET y = 2",
        "ROLLBACK TO SAVEPOINT sd_sp_1",
        "RELEASE SAVEPOINT sd_sp_1",
        "ROLLBACK",
    ]
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0


def test_nested_exception_caught_by_outer_preserves_outer_transaction():
    """9 & 10. Exception interne interceptée : ROLLBACK TO SAVEPOINT puis COMMIT externe valide."""
    mgr, created = _make_manager()

    with mgr.connect() as outer:
        outer.run("UPDATE public.profiles SET role = 'admin'")
        try:
            with mgr.connect() as inner:
                inner.run("INSERT INTO public.admin_audit_logs VALUES (1)")
                raise ValueError("audit table unavailable")
        except ValueError:
            pass
        outer.run("UPDATE public.admin_credentials SET is_super_admin = false")

    sqls = [cmd for cmd, _ in created[0].commands]
    assert sqls == [
        "BEGIN",
        "UPDATE public.profiles SET role = 'admin'",
        "SAVEPOINT sd_sp_1",
        "INSERT INTO public.admin_audit_logs VALUES (1)",
        "ROLLBACK TO SAVEPOINT sd_sp_1",
        "RELEASE SAVEPOINT sd_sp_1",
        "UPDATE public.admin_credentials SET is_super_admin = false",
        "COMMIT",
    ]
    assert mgr._depth == 0
    assert created[0].closed is False


def test_assign_or_update_role_never_returns_success_when_commit_fails():
    """Intégration unitaire : un échec de COMMIT dans assign_or_update_role ne doit jamais retourner success=True."""
    mgr = DatabaseConnectionManager()

    class _RoleFakeConn(_FakePgConnection):
        def run(self, sql: str, **params):
            normalized = " ".join(sql.split())
            self.commands.append((normalized, params))
            if normalized == "COMMIT":
                raise OSError(101, "Network unreachable during COMMIT")
            if "SELECT id, email, full_name, role FROM public.profiles WHERE id = :uid" in normalized:
                return [("owner-2", "o2@sd-chat.ai", "Owner 2", "owner")]
            if "SELECT COUNT(*) FROM public.profiles WHERE role = 'owner'" in normalized:
                return [(2,)]
            return []

    fake_conn = _RoleFakeConn()
    mgr._create_connection = lambda: fake_conn

    with (
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.invalidate_user_profile_cache") as mock_invalidate,
    ):
        with pytest.raises(TransactionCommitError) as exc_info:
            AdminService.assign_or_update_role(
                actor_admin_id="owner-1",
                actor_role="owner",
                payload=AssignRoleRequest(user_id="owner-2", role="admin", comment="test commit fail"),
            )

    assert exc_info.value.outcome_unknown is True
    assert fake_conn.closed is True
    assert mgr._conn is None
    assert mgr._depth == 0
    mock_invalidate.assert_not_called()


def test_savepoint_creation_failure_invalidates_root_even_if_caught():
    """2, 8, 9, 10, 11, 12. Échec création SAVEPOINT : bloque le COMMIT racine, ferme _conn, _depth=0 et libère _lock."""
    mgr, created = _make_manager(
        fail_on={"SAVEPOINT sd_sp_1": RuntimeError("savepoint limit reached")}
    )

    with pytest.raises(NestedTransactionError) as exc_info:
        with mgr.connect() as outer:
            outer.run("UPDATE t1 SET x = 1")
            try:
                with mgr.connect():
                    pass
            except NestedTransactionError as inner_err:
                assert "SAVEPOINT" in str(inner_err)
                assert inner_err.initial_error is not None

    assert "non récupérable" in str(exc_info.value).lower()
    sqls = [cmd for cmd, _ in created[0].commands]
    assert "COMMIT" not in sqls
    assert "ROLLBACK" in sqls
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0
    _assert_lock_released(mgr)


def test_rollback_to_savepoint_failure_preserves_initial_error_and_prevents_root_commit():
    """4, 8, 9, 10, 11, 12. Échec ROLLBACK TO SAVEPOINT : distingue erreur initiale et nettoyage, bloque COMMIT."""
    mgr, created = _make_manager(
        fail_on={"ROLLBACK TO SAVEPOINT sd_sp_1": OSError(104, "Connection reset")}
    )

    with pytest.raises(NestedTransactionError) as root_exc:
        with mgr.connect() as outer:
            outer.run("UPDATE t1 SET x = 1")
            try:
                with mgr.connect() as inner:
                    inner.run("INSERT INTO t2 VALUES (1)")
                    raise ValueError("erreur métier initiale")
            except NestedTransactionError as inner_err:
                # L'erreur initiale et l'erreur de nettoyage sont toutes deux préservées
                assert isinstance(inner_err.initial_error, ValueError)
                assert isinstance(inner_err.cleanup_error, OSError)
                assert isinstance(inner_err.__cause__, ValueError)

    sqls = [cmd for cmd, _ in created[0].commands]
    assert "COMMIT" not in sqls
    assert "ROLLBACK" in sqls
    assert "non récupérable" in str(root_exc.value).lower()
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0
    _assert_lock_released(mgr)


def test_release_savepoint_failure_propagates_and_prevents_root_commit():
    """6, 8, 9, 10, 11, 12. Échec RELEASE SAVEPOINT : propage l'erreur, bloque COMMIT racine et ferme _conn."""
    mgr, created = _make_manager(
        fail_on={"RELEASE SAVEPOINT sd_sp_1": pg8000.exceptions.DatabaseError("release failed")}
    )

    with pytest.raises(NestedTransactionError) as root_exc:
        with mgr.connect() as outer:
            outer.run("UPDATE t1 SET x = 1")
            try:
                with mgr.connect() as inner:
                    inner.run("INSERT INTO t2 VALUES (1)")
            except NestedTransactionError as inner_err:
                assert inner_err.cleanup_error is not None
                assert "RELEASE SAVEPOINT" in str(inner_err)

    sqls = [cmd for cmd, _ in created[0].commands]
    assert "COMMIT" not in sqls
    assert "ROLLBACK" in sqls
    assert "non récupérable" in str(root_exc.value).lower()
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0
    _assert_lock_released(mgr)


def test_all_existing_scenarios_release_lock():
    """12. Vérifie que le verrou _lock est libéré après succès, COMMIT échoué, HTTPException et imbrication."""
    mgr_ok, _ = _make_manager()
    with mgr_ok.connect():
        pass
    _assert_lock_released(mgr_ok)

    mgr_commit_fail, _ = _make_manager(fail_on={"COMMIT": RuntimeError("commit err")})
    with pytest.raises(TransactionCommitError):
        with mgr_commit_fail.connect():
            pass
    assert mgr_commit_fail._depth == 0
    assert mgr_commit_fail._conn is None
    _assert_lock_released(mgr_commit_fail)

    mgr_http, _ = _make_manager(fail_on={"ROLLBACK": RuntimeError("rb err")})
    with pytest.raises(HTTPException):
        with mgr_http.connect():
            raise HTTPException(status_code=400, detail="bad")
    assert mgr_http._depth == 0
    assert mgr_http._conn is None
    _assert_lock_released(mgr_http)


def test_log_audit_shared_conn_success_and_sql_or_network_failure_propagates():
    """Option A : log_audit(..., conn=conn) réussit normalement, et propage erreur SQL ou réseau avec ROLLBACK."""
    # 1. Succès
    mgr_ok, created_ok = _make_manager()
    with mgr_ok.connect() as conn:
        AdminService.log_audit(admin_id="admin-1", action="TEST_OK", conn=conn)
    sqls_ok = [cmd for cmd, _ in created_ok[0].commands]
    assert sqls_ok[0] == "BEGIN"
    assert any("INSERT INTO public.admin_audit_logs" in s for s in sqls_ok)
    assert sqls_ok[-1] == "COMMIT"

    # 2. Erreur SQL propagée -> ROLLBACK
    mgr_sql, created_sql = _make_manager(
        fail_on={"INSERT INTO public.admin_audit_logs": pg8000.exceptions.DatabaseError("constraint fail")}
    )
    with pytest.raises(pg8000.exceptions.DatabaseError, match="constraint fail"):
        with mgr_sql.connect() as conn:
            AdminService.log_audit(admin_id="admin-1", action="TEST_SQL_ERR", conn=conn)
    sqls_sql = [cmd for cmd, _ in created_sql[0].commands]
    assert "COMMIT" not in sqls_sql
    assert "ROLLBACK" in sqls_sql
    assert created_sql[0].closed is True
    assert mgr_sql._conn is None
    assert mgr_sql._depth == 0
    _assert_lock_released(mgr_sql)

    # 3. Erreur réseau propagée -> ROLLBACK
    mgr_net, created_net = _make_manager(
        fail_on={"INSERT INTO public.admin_audit_logs": OSError(104, "Connection reset")}
    )
    with pytest.raises(OSError, match="Connection reset"):
        with mgr_net.connect() as conn:
            AdminService.log_audit(admin_id="admin-1", action="TEST_NET_ERR", conn=conn)
    sqls_net = [cmd for cmd, _ in created_net[0].commands]
    assert "COMMIT" not in sqls_net
    assert "ROLLBACK" in sqls_net
    assert created_net[0].closed is True
    assert mgr_net._conn is None
    assert mgr_net._depth == 0
    _assert_lock_released(mgr_net)


def test_log_audit_without_conn_preserves_historical_non_blocking_behavior():
    """conn=None : conserve le comportement historique (absorbe l'erreur et journalise sans bloquer)."""
    mgr, created = _make_manager(
        fail_on={"INSERT INTO public.admin_audit_logs": RuntimeError("audit down")}
    )
    with patch("app.services.admin_service.db_manager", mgr):
        AdminService.log_audit(admin_id="admin-1", action="TEST_DETACHED", conn=None)

    sqls = [cmd for cmd, _ in created[0].commands]
    assert "COMMIT" not in sqls
    assert "ROLLBACK" in sqls
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0
    _assert_lock_released(mgr)


def test_control_center_update_application_settings_audit_failures_rollback():
    """Échec d'un audit intermédiaire ou du dernier audit dans update_application_settings -> ROLLBACK sans COMMIT."""
    from app.schemas.admin_schemas import ControlCenterApplicationUpdate
    from app.services.control_center_service import ControlCenterService

    for fail_on_call in (1, 2):
        mgr = DatabaseConnectionManager()
        audit_calls = {"count": 0}

        class _CCFakeConn(_FakePgConnection):
            def run(self, sql: str, **params):
                normalized = " ".join(sql.split())
                self.commands.append((normalized, params))
                if "SELECT key, value FROM public.system_settings" in normalized:
                    return []
                if "INSERT INTO public.admin_audit_logs" in normalized:
                    audit_calls["count"] += 1
                    if audit_calls["count"] == fail_on_call:
                        raise pg8000.exceptions.DatabaseError(f"audit fail #{fail_on_call}")
                return []

        fake_conn = _CCFakeConn()
        mgr._create_connection = lambda fc=fake_conn: fc

        payload = ControlCenterApplicationUpdate(
            maintenance_enabled=True,
            registrations_open=False,
        )
        with patch("app.services.control_center_service.db_manager", mgr):
            with pytest.raises(pg8000.exceptions.DatabaseError, match=f"audit fail #{fail_on_call}"):
                ControlCenterService.update_application_settings(
                    admin_id="owner-1",
                    payload=payload,
                )

        sqls = [cmd for cmd, _ in fake_conn.commands]
        assert "COMMIT" not in sqls
        assert "ROLLBACK" in sqls
        assert fake_conn.closed is True
        assert mgr._conn is None
        assert mgr._depth == 0
        _assert_lock_released(mgr)


def test_commit_in_failed_transaction_block_classified_as_confirmed_failure():
    """pg8000 lève InterfaceError('in failed transaction block') si COMMIT suit un 25P02 : outcome_unknown=False."""
    mgr, created = _make_manager(
        fail_on={"COMMIT": pg8000.exceptions.InterfaceError("in failed transaction block")}
    )

    with pytest.raises(TransactionCommitError) as exc_info:
        with mgr.connect() as conn:
            conn.run("SELECT 1")

    assert exc_info.value.outcome_unknown is False
    assert "non validée" in str(exc_info.value).lower()
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0
    _assert_lock_released(mgr)
