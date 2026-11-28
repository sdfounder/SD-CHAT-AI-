"""Tests hors-ligne Lot 3B : sécurisation de AdminService.authenticate_admin_google."""

import json
import logging
from unittest.mock import patch

import pg8000.exceptions
import pytest
from fastapi import HTTPException

from app.database.connection import DatabaseConnectionManager
from app.services.admin_service import AdminService


def _make_google_auth_db(
    existing_admins=None,
    user_rows=None,
    fail_audit: bool = False,
):
    """Gestionnaire DatabaseConnectionManager réel avec connexion pg8000 simulée."""
    mgr = DatabaseConnectionManager()
    created = []
    state = {
        "existing_admins": list(existing_admins or []),
        "user_rows": list(user_rows or []),
        "audit_details": None,
        "promoted": False,
    }

    class _FakeGoogleAuthConn:
        def __init__(self):
            self.commands = []
            self.closed = False

        def run(self, sql: str, **params):
            normalized = " ".join(sql.split())
            self.commands.append((normalized, params))

            if "SELECT pg_advisory_xact_lock" in normalized:
                return [(None,)]

            if "FROM public.profiles WHERE role IN ('owner', 'admin')" in normalized:
                return list(state["existing_admins"])

            if "SELECT id, role, is_suspended, email FROM public.profiles WHERE id = :uid" in normalized:
                return list(state["user_rows"])

            if normalized.startswith("INSERT INTO public.profiles"):
                state["promoted"] = True
                return []

            if "INSERT INTO public.admin_audit_logs" in normalized:
                if fail_audit:
                    raise pg8000.exceptions.DatabaseError("audit insert failed")
                state["audit_details"] = json.loads(params.get("det", "{}"))
                return []

            return []

        def close(self):
            self.closed = True

    def _create():
        c = _FakeGoogleAuthConn()
        created.append(c)
        return c

    mgr._create_connection = _create
    return mgr, created, state


def test_1_invalid_token_with_user_id_rejected_401():
    """1. Token invalide + user_id fourni -> HTTP 401, aucun contournement ni JWT."""
    with (
        patch("app.core.security.decode_supabase_jwt", side_effect=HTTPException(status_code=401, detail="invalid")),
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
    ):
        with pytest.raises(HTTPException) as exc_info:
            AdminService.authenticate_admin_google(
                token="bad-jwt-token-secret-xyz",
                email="attacker@sd-chat.ai",
                user_id="uid-owner",
            )
    assert exc_info.value.status_code == 401
    mock_jwt.assert_not_called()


def test_2_valid_token_inconsistent_user_id_rejected_401():
    """2. Token valide + user_id incohérent -> HTTP 401, aucun JWT."""
    with (
        patch("app.core.security.decode_supabase_jwt", return_value={"sub": "uid-token", "email": "a@sd-chat.ai"}),
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
    ):
        with pytest.raises(HTTPException) as exc_info:
            AdminService.authenticate_admin_google(
                token="valid-jwt-token",
                email="a@sd-chat.ai",
                user_id="uid-different",
            )
    assert exc_info.value.status_code == 401
    mock_jwt.assert_not_called()


def test_3_valid_token_consistent_identity_succeeds():
    """3. Token valide + identité cohérente -> poursuite normale et JWT émis."""
    mgr, _, _ = _make_google_auth_db(
        existing_admins=[("uid-admin", "admin@sd-chat.ai", "admin")],
        user_rows=[("uid-admin", "admin", False, "admin@sd-chat.ai")],
    )
    with (
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.core.security.decode_supabase_jwt", return_value={"sub": "uid-admin", "email": "admin@sd-chat.ai", "user_metadata": {"full_name": "Admin SD"}}),
    ):
        res = AdminService.authenticate_admin_google(
            token="valid-jwt-token",
            user_id="uid-admin",
        )
    assert res["admin"]["id"] == "uid-admin"
    assert res["admin"]["role"] == "admin"
    assert res["access_token"]


def test_4_no_token_uses_direct_identity_or_requires_fields():
    """4. Absence de token : accepte user_id + email si présents, sinon HTTP 400."""
    with pytest.raises(HTTPException) as exc_info:
        AdminService.authenticate_admin_google(token=None, email=None, user_id=None)
    assert exc_info.value.status_code == 400

    mgr, _, _ = _make_google_auth_db(
        existing_admins=[("uid-owner", "owner@sd-chat.ai", "owner")],
        user_rows=[("uid-owner", "owner", False, "owner@sd-chat.ai")],
    )
    with patch("app.services.admin_service.db_manager", mgr):
        res = AdminService.authenticate_admin_google(
            token=None,
            email="owner@sd-chat.ai",
            user_id="uid-owner",
        )
    assert res["admin"]["role"] == "owner"
    assert res["access_token"]


def test_5_and_6_existing_owner_or_admin_blocks_first_promotion():
    """5 & 6. Si un owner OU un admin existe déjà, aucune première promotion n'est possible."""
    for existing in (
        [("uid-owner", "owner@sd-chat.ai", "owner")],
        [("uid-admin", "admin@sd-chat.ai", "admin")],
    ):
        mgr, _, state = _make_google_auth_db(existing_admins=existing, user_rows=[])
        with (
            patch("app.services.admin_service.db_manager", mgr),
            patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
        ):
            with pytest.raises(HTTPException) as exc_info:
                AdminService.authenticate_admin_google(
                    token=None,
                    email="new@sd-chat.ai",
                    user_id="uid-new",
                )
        assert exc_info.value.status_code == 403
        assert state["promoted"] is False
        mock_jwt.assert_not_called()


def test_7_and_9_first_promotion_atomic_with_advisory_lock_and_audit_before_commit():
    """7 & 9. Aucun owner/admin -> promotion initiale atomique avec pg_advisory_xact_lock et audit avant COMMIT."""
    mgr, created, state = _make_google_auth_db(existing_admins=[], user_rows=[], fail_audit=False)
    call_order = []

    def _fake_jwt(uid, email, role="admin"):
        # Vérifie que la transaction de promotion est déjà commitée avant l'émission du JWT
        sqls_so_far = [cmd for cmd, _ in created[0].commands]
        assert "COMMIT" in sqls_so_far
        call_order.append("jwt")
        return "jwt-first-admin"

    with (
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.create_admin_access_token", side_effect=_fake_jwt),
    ):
        res = AdminService.authenticate_admin_google(
            token=None,
            email="founder@sd-chat.ai",
            full_name="Sekou Diaby",
            user_id="uid-founder",
        )

    assert len(created) == 1
    sqls = [cmd for cmd, _ in created[0].commands]
    assert any("pg_advisory_xact_lock" in s for s in sqls)
    audit_idx = [i for i, s in enumerate(sqls) if "INSERT INTO public.admin_audit_logs" in s]
    commit_idx = [i for i, s in enumerate(sqls) if s == "COMMIT"]
    assert len(audit_idx) == 1 and len(commit_idx) == 1
    assert audit_idx[0] < commit_idx[0]
    assert state["promoted"] is True
    assert state["audit_details"]["is_first_admin"] is True
    assert call_order == ["jwt"]
    assert res["access_token"] == "jwt-first-admin"


def test_8_first_promotion_audit_failure_rolls_back_and_emits_no_jwt():
    """8. Échec d'insertion d'audit pendant la promotion initiale -> ROLLBACK, aucun COMMIT, aucun JWT."""
    mgr, created, _ = _make_google_auth_db(existing_admins=[], user_rows=[], fail_audit=True)
    with (
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
    ):
        with pytest.raises(pg8000.exceptions.DatabaseError, match="audit insert failed"):
            AdminService.authenticate_admin_google(
                token=None,
                email="founder@sd-chat.ai",
                user_id="uid-founder",
            )

    sqls = [cmd for cmd, _ in created[0].commands]
    assert "COMMIT" not in sqls
    assert "ROLLBACK" in sqls
    assert created[0].closed is True
    assert mgr._conn is None
    assert mgr._depth == 0
    mock_jwt.assert_not_called()


def test_10_owner_and_admin_existing_allowed():
    """10. Owner et admin existants autorisés avec préservation de leur rôle."""
    for role in ("owner", "admin"):
        mgr, _, _ = _make_google_auth_db(
            existing_admins=[("uid-staff", f"{role}@sd-chat.ai", role)],
            user_rows=[("uid-staff", role, False, f"{role}@sd-chat.ai")],
        )
        with patch("app.services.admin_service.db_manager", mgr):
            res = AdminService.authenticate_admin_google(
                token=None,
                email=f"{role}@sd-chat.ai",
                user_id="uid-staff",
            )
        assert res["admin"]["role"] == role
        assert res["access_token"]


def test_11_support_analyst_user_rejected_403():
    """11. support, analyst et user refusés HTTP 403 et jamais auto-promus."""
    for role in ("support", "analyst", "user"):
        mgr, _, state = _make_google_auth_db(
            existing_admins=[("uid-owner", "owner@sd-chat.ai", "owner")],
            user_rows=[(f"uid-{role}", role, False, f"{role}@sd-chat.ai")],
        )
        with (
            patch("app.services.admin_service.db_manager", mgr),
            patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
        ):
            with pytest.raises(HTTPException) as exc_info:
                AdminService.authenticate_admin_google(
                    token=None,
                    email=f"{role}@sd-chat.ai",
                    user_id=f"uid-{role}",
                )
        assert exc_info.value.status_code == 403
        assert state["promoted"] is False
        mock_jwt.assert_not_called()


def test_12_suspended_account_rejected_403():
    """12. Compte administrateur suspendu -> HTTP 403, aucun JWT."""
    mgr, _, _ = _make_google_auth_db(
        existing_admins=[("uid-admin", "admin@sd-chat.ai", "admin")],
        user_rows=[("uid-admin", "admin", True, "admin@sd-chat.ai")],
    )
    with (
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.services.admin_service.create_admin_access_token") as mock_jwt,
    ):
        with pytest.raises(HTTPException) as exc_info:
            AdminService.authenticate_admin_google(
                token=None,
                email="admin@sd-chat.ai",
                user_id="uid-admin",
            )
    assert exc_info.value.status_code == 403
    mock_jwt.assert_not_called()


def test_13_and_14_existing_admin_audit_failure_hybrid_critical_alert_no_secret_leak(caplog):
    """13 & 14. Échec d'audit pour admin existant : connexion maintenue, alerte CRITICAL sans secret ni token."""
    mgr, _, _ = _make_google_auth_db(
        existing_admins=[("uid-owner", "owner@sd-chat.ai", "owner")],
        user_rows=[("uid-owner", "owner", False, "owner@sd-chat.ai")],
        fail_audit=True,
    )
    raw_input_token = "SECRET-SUPABASE-JWT-DO-NOT-LOG"
    issued_admin_jwt = "ISSUED-INTERNAL-ADMIN-JWT-DO-NOT-LOG"

    with (
        caplog.at_level(logging.WARNING),
        patch("app.services.admin_service.db_manager", mgr),
        patch("app.core.security.decode_supabase_jwt", return_value={"sub": "uid-owner", "email": "owner@sd-chat.ai"}),
        patch("app.services.admin_service.create_admin_access_token", return_value=issued_admin_jwt),
    ):
        res = AdminService.authenticate_admin_google(
            token=raw_input_token,
            user_id="uid-owner",
        )

    assert res["access_token"] == issued_admin_jwt
    assert res["admin"]["role"] == "owner"

    critical_records = [r for r in caplog.records if r.levelno == logging.CRITICAL]
    assert len(critical_records) == 1
    assert "ALERTE CRITIQUE AUDIT" in critical_records[0].getMessage()

    all_logs = "\n".join(r.getMessage() for r in caplog.records)
    assert raw_input_token not in all_logs
    assert issued_admin_jwt not in all_logs
