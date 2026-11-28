"""Tests hors-ligne Lot 3A : sécurisation de AdminService.authenticate_admin et verrou partagé 9331429."""

import json
import logging
import threading
from types import SimpleNamespace
from unittest.mock import patch

import pg8000.exceptions
import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.database.connection import DatabaseConnectionManager
from app.services.admin_service import AdminService


def _make_auth_db(
    cred_rows=None,
    profile_rows=None,
    fail_audit: bool = False,
):
    """Gestionnaire DatabaseConnectionManager réel avec connexion pg8000 simulée."""
    mgr = DatabaseConnectionManager()
    created = []
    state = {
        "cred_rows": list(cred_rows or []),
        "profile_rows": list(profile_rows or []),
        "audit_logs": [],
        "error_logs": [],
    }

    class _FakeAuthConn:
        def __init__(self):
            self.commands = []
            self.closed = False

        def run(self, sql: str, **params):
            normalized = " ".join(sql.split())
            self.commands.append((normalized, params))

            if "FROM public.admin_credentials c" in normalized:
                return list(state["cred_rows"])

            if "SELECT role, is_suspended, full_name FROM public.profiles WHERE id = :uid" in normalized:
                return list(state["profile_rows"])

            if "INSERT INTO public.admin_audit_logs" in normalized:
                if fail_audit:
                    raise pg8000.exceptions.DatabaseError("audit insert failed")
                state["audit_logs"].append(
                    {
                        "admin_id": params.get("aid"),
                        "action": params.get("act"),
                        "details": json.loads(params.get("det", "{}")),
                    }
                )
                return []

            return []

        def close(self):
            self.closed = True

    def _create():
        c = _FakeAuthConn()
        created.append(c)
        return c

    mgr._create_connection = _create
    return mgr, created, state


def test_1_admin_credentials_success_and_audit(caplog):
    """1, 13, 17, 20. Succès admin_credentials -> JWT avec rôle réel + trace ADMIN_LOGIN sans fuite."""
    mgr, _, state = _make_auth_db(
        cred_rows=[("uid-owner", "owner@sd-chat.ai", "Founder", "owner", False, True)]
    )
    secret_pw = "SuperSecretOwnerPass!99"
    issued_jwt = "INTERNAL-JWT-OWNER-DO-NOT-LOG"

    with (
        caplog.at_level(logging.INFO),
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.create_admin_access_token", return_value=issued_jwt) as mock_jwt,
    ):
        res = AdminService.authenticate_admin("owner@sd-chat.ai", secret_pw, ip_address="127.0.0.1")

    mock_jwt.assert_called_once_with("uid-owner", "owner@sd-chat.ai", role="owner")
    assert res["access_token"] == issued_jwt
    assert res["admin"]["role"] == "owner"
    assert len(state["audit_logs"]) == 1
    audit = state["audit_logs"][0]
    assert audit["action"] == "ADMIN_LOGIN"
    assert audit["details"]["auth_method"] == "admin_credentials"
    assert audit["details"]["role"] == "owner"
    assert audit["details"]["outcome"] == "success"

    all_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert secret_pw not in all_logs
    assert issued_jwt not in all_logs


def test_2_bcrypt_failure_rejected_401_and_logged(caplog):
    """2, 15, 17, 18. Échec bcrypt -> HTTP 401, refus journalisé, aucun JWT, aucun secret dans les logs."""
    mgr, _, _ = _make_auth_db(
        cred_rows=[("uid-owner", "owner@sd-chat.ai", "Founder", "owner", False, False)]
    )
    bad_pw = "WrongPassword!123"

    with (
        caplog.at_level(logging.INFO),
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.AdminService.log_system_error") as mock_err,
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
    ):
        with pytest.raises(HTTPException) as exc_info:
            AdminService.authenticate_admin("owner@sd-chat.ai", bad_pw)

    assert exc_info.value.status_code == 401
    mock_jwt.assert_not_called()
    mock_err.assert_called_once()
    assert mock_err.call_args.kwargs["error_type"] == "LOGIN_FAILED"
    assert bad_pw not in "\n".join(r.getMessage() for r in caplog.records)


def test_3_and_4_secret_file_success_and_wrong_secret(caplog):
    """3, 4, 13, 15, 17, 18. .sd_admin_secret.txt succès audité et secret incorrect refusé sans fuite."""
    secret_creds = {"email": "founder@sd.ai", "password": "VerySecretFilePass!77", "uid": "uid-secret"}
    mgr_ok, _, state_ok = _make_auth_db(cred_rows=[])

    with (
        caplog.at_level(logging.INFO),
        patch("app.services.admin_service.db_manager", mgr_ok),
        patch("app.services.admin_service.AdminService._read_admin_secret_file", return_value=secret_creds),
        patch("app.services.admin_service.create_admin_access_token", return_value="jwt-secret-ok"),
    ):
        res = AdminService.authenticate_admin("founder@sd.ai", "VerySecretFilePass!77")

    assert res["access_token"] == "jwt-secret-ok"
    assert state_ok["audit_logs"][0]["action"] == "ADMIN_LOGIN"
    assert state_ok["audit_logs"][0]["details"]["auth_method"] == "admin_secret_file"

    # Secret incorrect
    mgr_bad, _, _ = _make_auth_db(cred_rows=[])
    with (
        caplog.at_level(logging.INFO),
        patch("app.services.admin_service.db_manager", mgr_bad),
        patch("app.services.admin_service.AdminService._read_admin_secret_file", return_value=secret_creds),
        patch("app.services.admin_service.AdminService.log_system_error") as mock_err,
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
        patch("app.database.supabase.supabase") as mock_supa,
    ):
        mock_supa.auth.sign_in_with_password.return_value = SimpleNamespace(user=None)
        with pytest.raises(HTTPException) as exc_info:
            AdminService.authenticate_admin("founder@sd.ai", "WrongSecretAttempt")

    assert exc_info.value.status_code == 401
    mock_jwt.assert_not_called()
    error_types = [c.kwargs["error_type"] for c in mock_err.call_args_list]
    assert "SECRET_LOGIN_FAILED" in error_types
    all_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert "VerySecretFilePass!77" not in all_logs
    assert "WrongSecretAttempt" not in all_logs


def test_5_6_19_dev_fallback_only_in_development(caplog):
    """5, 6, 13, 17, 19. Fallback dev autorisé uniquement si environment=='development', refusé sinon."""
    mgr_ok, _, state_ok = _make_auth_db(cred_rows=[])
    with (
        caplog.at_level(logging.INFO),
        patch.object(settings, "environment", "development"),
        patch("app.services.admin_service.db_manager", mgr_ok),
        patch("app.services.admin_service.AdminService._read_admin_secret_file", return_value={"email": "", "password": "", "uid": ""}),
        patch("app.services.admin_service.create_admin_access_token", return_value="jwt-dev"),
    ):
        res = AdminService.authenticate_admin("test-admin@sd.media", "TestAdmin2026!")

    assert res["access_token"] == "jwt-dev"
    assert state_ok["audit_logs"][0]["action"] == "ADMIN_LOGIN"
    assert state_ok["audit_logs"][0]["details"]["auth_method"] == "dev_fallback"
    assert "TestAdmin2026!" not in "\n".join(r.getMessage() for r in caplog.records)

    for env_name in ("production", "staging", "", None):
        mgr_bad, _, _ = _make_auth_db(cred_rows=[])
        with (
            patch.object(settings, "environment", env_name),
            patch("app.services.admin_service.db_manager", mgr_bad),
            patch("app.services.admin_service.AdminService._read_admin_secret_file", return_value={"email": "", "password": "", "uid": ""}),
            patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
            patch("app.database.supabase.supabase") as mock_supa,
        ):
            mock_supa.auth.sign_in_with_password.return_value = SimpleNamespace(user=None)
            with pytest.raises(HTTPException) as exc_info:
                AdminService.authenticate_admin("test-admin@sd.media", "TestAdmin2026!")
        assert exc_info.value.status_code == 401
        mock_jwt.assert_not_called()


@pytest.mark.parametrize("role", ["owner", "admin"])
def test_7_and_8_supabase_auth_owner_and_admin_succeed_with_audit(role):
    """7 & 8 & 13. Succès Supabase Auth pour owner et admin avec trace ADMIN_LOGIN."""
    mgr, _, state = _make_auth_db(
        cred_rows=[],
        profile_rows=[(role, False, f"{role.title()} User")],
    )
    with (
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.AdminService._read_admin_secret_file", return_value={"email": "", "password": "", "uid": ""}),
        patch("app.services.admin_service.create_admin_access_token", return_value=f"jwt-{role}") as mock_jwt,
        patch("app.database.supabase.supabase") as mock_supa,
    ):
        mock_supa.auth.sign_in_with_password.return_value = SimpleNamespace(user=SimpleNamespace(id=f"uid-{role}"))
        res = AdminService.authenticate_admin(f"{role}@sd-chat.ai", "ValidPass!123")

    mock_jwt.assert_called_once_with(f"uid-{role}", f"{role}@sd-chat.ai", role=role)
    assert res["admin"]["role"] == role
    assert state["audit_logs"][0]["details"]["auth_method"] == "supabase_auth"
    assert state["audit_logs"][0]["details"]["role"] == role


@pytest.mark.parametrize("role", ["support", "analyst", "user"])
def test_9_supabase_auth_rejects_support_analyst_user_403(role):
    """9 & 15 & 18. support, analyst et user refusés HTTP 403 via Supabase Auth, aucun JWT."""
    mgr, _, _ = _make_auth_db(
        cred_rows=[],
        profile_rows=[(role, False, "Staff")],
    )
    with (
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.AdminService._read_admin_secret_file", return_value={"email": "", "password": "", "uid": ""}),
        patch("app.services.admin_service.AdminService.log_system_error") as mock_err,
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
        patch("app.database.supabase.supabase") as mock_supa,
    ):
        mock_supa.auth.sign_in_with_password.return_value = SimpleNamespace(user=SimpleNamespace(id=f"uid-{role}"))
        with pytest.raises(HTTPException) as exc_info:
            AdminService.authenticate_admin(f"{role}@sd-chat.ai", "ValidPass!123")

    assert exc_info.value.status_code == 403
    mock_jwt.assert_not_called()
    assert mock_err.call_args.kwargs["error_type"] == "ROLE_UNAUTHORIZED"


def test_10_and_11_suspended_and_missing_profile_rejected_403():
    """10 & 11 & 15 & 18. Compte suspendu (admin_credentials & Supabase) et profil absent -> 403, aucun JWT."""
    # Compte suspendu dans admin_credentials
    mgr_susp1, _, _ = _make_auth_db(
        cred_rows=[("uid-s1", "s1@sd-chat.ai", "Susp", "admin", True, True)]
    )
    with (
        patch("app.services.admin_service.db_manager", mgr_susp1),
        patch("app.services.admin_service.AdminService.log_system_error") as mock_err1,
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt1,
    ):
        with pytest.raises(HTTPException) as exc1:
            AdminService.authenticate_admin("s1@sd-chat.ai", "pw")
    assert exc1.value.status_code == 403
    mock_jwt1.assert_not_called()
    assert mock_err1.call_args.kwargs["error_type"] == "ACCOUNT_SUSPENDED"

    # Profil absent via Supabase Auth
    mgr_missing, _, _ = _make_auth_db(cred_rows=[], profile_rows=[])
    with (
        patch("app.services.admin_service.db_manager", mgr_missing),
        patch("app.services.admin_service.AdminService._read_admin_secret_file", return_value={"email": "", "password": "", "uid": ""}),
        patch("app.services.admin_service.AdminService.log_system_error") as mock_err2,
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt2,
        patch("app.database.supabase.supabase") as mock_supa,
    ):
        mock_supa.auth.sign_in_with_password.return_value = SimpleNamespace(user=SimpleNamespace(id="uid-missing"))
        with pytest.raises(HTTPException) as exc2:
            AdminService.authenticate_admin("missing@sd-chat.ai", "pw")
    assert exc2.value.status_code == 403
    mock_jwt2.assert_not_called()
    assert mock_err2.call_args.kwargs["error_type"] == "PROFILE_NOT_FOUND"


def test_12_supabase_provider_outage_returns_503_vs_bad_credentials_401():
    """12 & 15 & 18. Panne Supabase Auth -> 503 PROVIDER_UNAVAILABLE ; mauvais identifiants -> 401."""
    mgr, _, _ = _make_auth_db(cred_rows=[])
    with (
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.AdminService._read_admin_secret_file", return_value={"email": "", "password": "", "uid": ""}),
        patch("app.services.admin_service.AdminService.log_system_error") as mock_err,
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
        patch("app.database.supabase.supabase") as mock_supa,
    ):
        mock_supa.auth.sign_in_with_password.side_effect = OSError("Supabase Auth timeout")
        with pytest.raises(HTTPException) as exc_info:
            AdminService.authenticate_admin("admin@sd-chat.ai", "pw")

    assert exc_info.value.status_code == 503
    mock_jwt.assert_not_called()
    assert mock_err.call_args.kwargs["error_type"] == "PROVIDER_UNAVAILABLE"

    # Contraste avec mauvais mot de passe Supabase (status=400)
    class _CredErr(Exception):
        status = 400

    with (
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.AdminService._read_admin_secret_file", return_value={"email": "", "password": "", "uid": ""}),
        patch("app.services.admin_service.AdminService.log_system_error") as mock_err_cred,
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt_cred,
        patch("app.database.supabase.supabase") as mock_supa,
    ):
        mock_supa.auth.sign_in_with_password.side_effect = _CredErr("Invalid login credentials")
        with pytest.raises(HTTPException) as exc_cred:
            AdminService.authenticate_admin("admin@sd-chat.ai", "wrong")

    assert exc_cred.value.status_code == 401
    mock_jwt_cred.assert_not_called()
    assert mock_err_cred.call_args.kwargs["error_type"] == "LOGIN_FAILED"


def test_14_and_16_audit_or_error_logger_failure_behavior(caplog):
    """14 & 16. Échec audit sur login maintient l'accès avec CRITICAL ; échec log_system_error ne masque pas 401."""
    # 14. Échec audit sur login réussi -> accès maintenu + CRITICAL sans JWT/password
    mgr_fail, _, _ = _make_auth_db(
        cred_rows=[("uid-owner", "owner@sd-chat.ai", "Founder", "owner", False, True)],
        fail_audit=True,
    )
    with (
        caplog.at_level(logging.WARNING),
        patch("app.services.admin_service.db_manager", mgr_fail),
        patch("app.services.admin_service.create_admin_access_token", return_value="JWT-KEEP-SECRET"),
    ):
        res = AdminService.authenticate_admin("owner@sd-chat.ai", "PW-KEEP-SECRET")

    assert res["access_token"] == "JWT-KEEP-SECRET"
    criticals = [r.getMessage() for r in caplog.records if r.levelno == logging.CRITICAL]
    assert len(criticals) == 1
    assert "ALERTE CRITIQUE AUDIT" in criticals[0]
    assert "JWT-KEEP-SECRET" not in criticals[0]
    assert "PW-KEEP-SECRET" not in criticals[0]

    # 16. Échec de log_system_error ne masque pas 401
    mgr_bad, _, _ = _make_auth_db(
        cred_rows=[("uid-owner", "owner@sd-chat.ai", "Founder", "owner", False, False)]
    )
    with (
        patch("app.services.admin_service.db_manager", mgr_bad),
        patch("app.services.admin_service.AdminService.log_system_error", side_effect=RuntimeError("logger down")),
    ):
        with pytest.raises(HTTPException) as exc_info:
            AdminService.authenticate_admin("owner@sd-chat.ai", "wrong")
    assert exc_info.value.status_code == 401


def test_21_22_23_24_shared_advisory_lock_9331429_and_concurrent_first_promotion():
    """21, 22, 23, 24. Même verrou 9331429 dans register_first_admin et authenticate_admin_google, ordre, rollback et concurrence."""
    shared_state = {"admins": [], "audits": []}
    advisory_mutex = threading.Lock()
    barrier = threading.Barrier(2)

    class _ConcurrentMgr:
        def __init__(self, fail_audit: bool = False):
            self.fail_audit = fail_audit
            self.commands = []

        def connect(self):
            from contextlib import contextmanager

            @contextmanager
            def _ctx():
                tx_admins = list(shared_state["admins"])
                tx_audits = list(shared_state["audits"])
                locked = False

                class _Conn:
                    def run(inner_self, sql: str, **params):
                        nonlocal locked
                        norm = " ".join(sql.split())
                        self.commands.append(norm)
                        if "SELECT pg_advisory_xact_lock(9331429)" in norm:
                            advisory_mutex.acquire()
                            locked = True
                            return [(None,)]
                        if "SELECT COUNT(*) FROM public.admin_credentials" in norm:
                            return [(len(tx_admins),)]
                        if "FROM public.profiles WHERE role IN ('owner', 'admin')" in norm:
                            return [(a, "a@sd.ai", "admin") for a in tx_admins]
                        if "SELECT id, full_name FROM public.profiles WHERE LOWER(email)" in norm:
                            return []
                        if "SELECT id, role, is_suspended, email FROM public.profiles WHERE id = :uid" in norm:
                            return []
                        if norm.startswith("INSERT INTO public.profiles"):
                            tx_admins.append(params["uid"])
                            return []
                        if "INSERT INTO public.admin_audit_logs" in norm:
                            if self.fail_audit:
                                raise pg8000.exceptions.DatabaseError("audit failed")
                            tx_audits.append(params["act"])
                            return []
                        return []

                try:
                    yield _Conn()
                except Exception:
                    self.commands.append("ROLLBACK")
                    raise
                else:
                    shared_state["admins"] = tx_admins
                    shared_state["audits"] = tx_audits
                    self.commands.append("COMMIT")
                finally:
                    if locked:
                        advisory_mutex.release()

            return _ctx()

    # 22 & 23. Ordre verrou -> mutation -> audit -> COMMIT et rollback sans JWT sur échec d'audit
    mgr_fail = _ConcurrentMgr(fail_audit=True)
    with (
        patch("app.services.admin_service.db_manager", mgr_fail),
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt_fail,
    ):
        with pytest.raises(pg8000.exceptions.DatabaseError):
            AdminService.register_first_admin("first@sd-chat.ai", "StrongPass!123", user_id="uid-1")
    assert "ROLLBACK" in mgr_fail.commands
    assert "COMMIT" not in mgr_fail.commands
    assert shared_state["admins"] == []
    mock_jwt_fail.assert_not_called()

    # 21 & 24. Concurrence simultanée entre register_first_admin et authenticate_admin_google
    mgr_conc = _ConcurrentMgr(fail_audit=False)
    results = []
    errors = []

    def _run_register():
        barrier.wait(timeout=2)
        try:
            r = AdminService.register_first_admin("r@sd-chat.ai", "StrongPass!123", user_id="uid-reg")
            results.append(("register", r["admin"]["id"]))
        except HTTPException as e:
            errors.append(("register", e.status_code))

    def _run_google():
        barrier.wait(timeout=2)
        try:
            r = AdminService.authenticate_admin_google(token=None, email="g@sd-chat.ai", user_id="uid-goo")
            results.append(("google", r["admin"]["id"]))
        except HTTPException as e:
            errors.append(("google", e.status_code))

    with (
        patch("app.services.admin_service.db_manager", mgr_conc),
        patch("app.services.admin_service.invalidate_user_profile_cache"),
        patch("app.services.admin_service.os.path.exists", return_value=False),
        patch("app.database.supabase.supabase") as mock_supa,
    ):
        mock_supa.auth.sign_up.return_value = None
        t1 = threading.Thread(target=_run_register)
        t2 = threading.Thread(target=_run_google)
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)

    # Exactement 1 seule première promotion réussit et l'autre échoue en 403
    assert len(results) == 1
    assert len(errors) == 1
    assert errors[0][1] == 403
    assert len(shared_state["admins"]) == 1
    assert len(shared_state["audits"]) == 1
    assert mgr_conc.commands.count("SELECT pg_advisory_xact_lock(9331429)") == 2
