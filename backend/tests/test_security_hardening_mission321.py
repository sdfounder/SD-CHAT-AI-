import inspect
import ssl
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from app.core.config import Settings
from app.core.security import create_admin_access_token, create_user_access_token
from app.database.connection import DatabaseConnectionManager
from app.repositories.chat_repository import ChatRepository
from app.services.admin_service import AdminService


def test_settings_no_hardcoded_secrets_or_wildcard_cors(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    s = Settings(_env_file=None)
    assert s.database_url == ""
    assert s.supabase_jwt_secret == ""
    assert "*" not in s.cors_origins


def test_ensure_user_profile_never_auto_promotes_admin():
    mock_conn = MagicMock()

    @contextmanager
    def fake_connect():
        yield mock_conn

    ChatRepository._verified_profiles.discard("user-first-test")
    with patch("app.repositories.chat_repository.db_manager.connect", fake_connect):
        ChatRepository.ensure_user_profile("user-first-test", email="first@example.com")

    assert mock_conn.run.call_count == 1
    _, kwargs = mock_conn.run.call_args
    assert kwargs["role"] == "user"
    assert kwargs["tier"] == "free"


def test_create_tokens_require_configured_jwt_secret():
    with patch("app.core.security.settings.supabase_jwt_secret", ""):
        with pytest.raises(RuntimeError):
            create_user_access_token("u1", "u1@example.com")
        with pytest.raises(RuntimeError):
            create_admin_access_token("a1", "a1@example.com")


def test_database_connection_enforces_tls_and_requires_url():
    mgr = DatabaseConnectionManager()
    with patch("app.database.connection.settings.database_url", ""):
        with pytest.raises(RuntimeError):
            mgr._create_connection()

    with (
        patch(
            "app.database.connection.settings.database_url",
            "postgresql://user:pass@db.example.com:5432/postgres",
        ),
        patch("app.database.connection.pg8000.native.Connection") as mock_pg,
    ):
        mgr._create_connection()
        _, kwargs = mock_pg.call_args
        ssl_ctx = kwargs["ssl_context"]
        assert ssl_ctx.verify_mode == ssl.CERT_REQUIRED
        assert ssl_ctx.check_hostname is True


def test_admin_secret_reader_has_no_hardcoded_password():
    src = inspect.getsource(AdminService._read_admin_secret_file)
    assert "x5$XguqWZV" not in src
    assert "admin@sd.media" not in src


def test_database_connection_supports_custom_ca_and_fails_closed():
    mgr = DatabaseConnectionManager()
    with (
        patch("app.database.connection.settings.database_url", "postgresql://user:pass@db.example.com:5432/postgres"),
        patch("app.database.connection.settings.database_ssl_ca_file", "/nonexistent/prod-ca-2021.crt"),
    ):
        with pytest.raises(RuntimeError):
            mgr._create_connection()


def test_get_current_admin_user_fastapi_depends_and_direct_call():
    import asyncio
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient
    from app.core.security import AuthenticatedUser, get_current_admin_user, invalidate_user_profile_cache

    test_secret = "unit-test-jwt-secret-key-32bytes-minimum!"
    admin_id = "admin-test-uid-1"
    user_id = "regular-test-uid-2"
    invalidate_user_profile_cache()

    def make_fake_connect(role_val: str, is_suspended: bool = False, is_super: bool = False):
        @contextmanager
        def _connect():
            conn = MagicMock()

            def _run(query, **kwargs):
                q = " ".join(query.split())
                if "admin_credentials" in q:
                    return [(role_val, is_suspended, is_super)]
                if "SELECT role, is_suspended FROM public.profiles" in q:
                    return [(role_val, is_suspended)]
                if "FROM public.profiles" in q:
                    return [(role_val, is_suspended, "free", "active", None, None, None)]
                if "FROM public.system_settings" in q:
                    return []
                return []

            conn.run.side_effect = _run
            yield conn

        return _connect

    app = FastAPI()

    @app.get("/admin-check")
    async def _admin_check(admin: AuthenticatedUser = Depends(get_current_admin_user)):
        return {"id": admin.id, "role": admin.role}

    with patch("app.core.security.settings.supabase_jwt_secret", test_secret):
        admin_token = create_admin_access_token(admin_id, "admin@example.com", role="admin")
        user_token = create_user_access_token(user_id, "user@example.com", role="user")

        with patch("app.database.connection.db_manager.connect", make_fake_connect("admin")):
            client = TestClient(app)
            resp = client.get("/admin-check", headers={"Authorization": f"Bearer {admin_token}"})
            assert resp.status_code == 200
            assert resp.json() == {"id": admin_id, "role": "admin"}

            direct_admin = asyncio.run(get_current_admin_user(authorization=f"Bearer {admin_token}"))
            assert direct_admin.id == admin_id
            assert direct_admin.role == "admin"

        invalidate_user_profile_cache()
        with patch("app.database.connection.db_manager.connect", make_fake_connect("user")):
            client = TestClient(app)
            resp = client.get("/admin-check", headers={"Authorization": f"Bearer {user_token}"})
            assert resp.status_code == 403
