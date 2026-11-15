"""Tests de validation de l'architecture CSRF Flutter Web (Mission 3.3.14.5)."""

import logging
import time
from unittest.mock import patch

from fastapi.testclient import TestClient
import jwt

from app.core.config import settings
from app.core.security import (
    create_admin_access_token,
    create_user_access_token,
    invalidate_user_profile_cache,
)
from app.main import app


TEST_JWT_SECRET = "test-jwt-secret-mission-33145-32chars"
ALLOWED_ORIGIN = "https://sd-chat-admin.web.app"


def _fake_db(role: str = "authenticated"):
    class FakeConn:
        def run(self, sql, **kwargs):
            if "system_settings" in sql:
                return []
            if "admin_credentials" in sql:
                return [(role, False, role == "admin")]
            return [(role, "free", "active", None, None)]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    return lambda: FakeConn()


def test_web_session_restore_csrf_token_and_no_jwt_leak(caplog):
    invalidate_user_profile_cache()
    with (
        patch("app.core.security.settings.supabase_jwt_secret", TEST_JWT_SECRET),
        patch("app.database.connection.db_manager.connect", _fake_db("authenticated")),
        caplog.at_level(logging.DEBUG),
    ):
        session_jwt = create_user_access_token("web-user-1", "web1@example.com")
        client = TestClient(app)
        client.cookies.set(settings.sd_chat_session_cookie_name, session_jwt)

        # Origine non autorisée rejetée 403
        r_bad_origin = client.get(
            "/api/v1/auth/sd-id/session",
            headers={"Origin": "https://evil.example.com"},
        )
        assert r_bad_origin.status_code == 403

        # Restauration valide avec origine autorisée
        r_ok = client.get(
            "/api/v1/auth/sd-id/session",
            headers={"Origin": ALLOWED_ORIGIN},
        )
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["authenticated"] is True
        assert body["user"]["id"] == "web-user-1"
        csrf_token = body.get("csrf_token")
        assert isinstance(csrf_token, str) and "." in csrf_token
        assert settings.sd_chat_csrf_cookie_name in r_ok.cookies

        # Aucun JWT exposé dans la réponse ni dans les logs
        assert session_jwt not in r_ok.text
        assert "access_token" not in body
        assert session_jwt not in caplog.text


def test_web_session_absent_expired_invalid_and_relogin():
    invalidate_user_profile_cache()
    with (
        patch("app.core.security.settings.supabase_jwt_secret", TEST_JWT_SECRET),
        patch("app.database.connection.db_manager.connect", _fake_db("authenticated")),
    ):
        client = TestClient(app)

        # Session absente -> 401
        assert client.get("/api/v1/auth/sd-id/session", headers={"Origin": ALLOWED_ORIGIN}).status_code == 401

        # Session invalide -> 401
        client.cookies.set(settings.sd_chat_session_cookie_name, "invalid.jwt.token")
        assert client.get("/api/v1/auth/sd-id/session", headers={"Origin": ALLOWED_ORIGIN}).status_code == 401

        # Session expirée -> 401
        expired_jwt = jwt.encode(
            {"sub": "web-user-2", "exp": int(time.time()) - 60, "aud": "authenticated"},
            TEST_JWT_SECRET,
            algorithm="HS256",
        )
        client.cookies.set(settings.sd_chat_session_cookie_name, expired_jwt)
        assert client.get("/api/v1/auth/sd-id/session", headers={"Origin": ALLOWED_ORIGIN}).status_code == 401

        # Reconnexion avec nouveau JWT -> restauration + nouveau jeton CSRF valide
        fresh_jwt = create_user_access_token("web-user-2", "web2@example.com")
        client.cookies.set(settings.sd_chat_session_cookie_name, fresh_jwt)
        r_fresh = client.get("/api/v1/auth/sd-id/session", headers={"Origin": ALLOWED_ORIGIN})
        assert r_fresh.status_code == 200
        assert r_fresh.json()["csrf_token"]


def test_web_mutating_request_and_logout_with_restored_csrf():
    invalidate_user_profile_cache()
    with (
        patch("app.core.security.settings.supabase_jwt_secret", TEST_JWT_SECRET),
        patch("app.database.connection.db_manager.connect", _fake_db("authenticated")),
        patch("app.api.v1.endpoints.conversations.ChatRepository.create_conversation", return_value={
            "id": "conv-web-1",
            "user_id": "web-user-3",
            "title": "Test Web",
            "model": "gemini-3.8-flash",
            "system_prompt": None,
            "is_archived": False,
            "is_pinned": False,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }),
    ):
        session_jwt = create_user_access_token("web-user-3", "web3@example.com")
        client = TestClient(app)
        client.cookies.set(settings.sd_chat_session_cookie_name, session_jwt)

        r_sess = client.get("/api/v1/auth/sd-id/session", headers={"Origin": ALLOWED_ORIGIN})
        assert r_sess.status_code == 200
        csrf_token = r_sess.json()["csrf_token"]

        # Jeton CSRF incorrect -> 403
        r_bad_csrf = client.post(
            "/api/v1/conversations",
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": "wrong.token"},
            json={"title": "Test Web"},
        )
        assert r_bad_csrf.status_code == 403

        # Requête mutante acceptée avec cookie + CSRF valides -> 201
        r_ok = client.post(
            "/api/v1/conversations",
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf_token},
            json={"title": "Test Web"},
        )
        assert r_ok.status_code == 201

        # Logout Web avec CSRF -> 200 et suppression des deux cookies
        r_logout = client.post(
            "/api/v1/auth/sd-id/logout",
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf_token},
            json={},
        )
        assert r_logout.status_code == 200
        set_cookies = r_logout.headers.get_list("set-cookie")
        assert any(settings.sd_chat_session_cookie_name in c and "Max-Age=0" in c for c in set_cookies)
        assert any(settings.sd_chat_csrf_cookie_name in c and "Max-Age=0" in c for c in set_cookies)
        assert session_jwt not in r_logout.text


def test_android_and_admin_bearer_without_csrf():
    invalidate_user_profile_cache()
    with (
        patch("app.core.security.settings.supabase_jwt_secret", TEST_JWT_SECRET),
        patch("app.database.connection.db_manager.connect", _fake_db("admin")),
        patch("app.api.v1.endpoints.conversations.ChatRepository.create_conversation", return_value={
            "id": "conv-android-1",
            "user_id": "android-1",
            "title": "Android",
            "model": "gemini-3.8-flash",
            "system_prompt": None,
            "is_archived": False,
            "is_pinned": False,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }),
    ):
        client = TestClient(app)
        android_tok = create_user_access_token("android-1", "android@example.com")
        r_sess_bearer = client.get(
            "/api/v1/auth/sd-id/session",
            headers={"Authorization": f"Bearer {android_tok}"},
        )
        assert r_sess_bearer.status_code == 200
        assert "csrf_token" not in r_sess_bearer.json()

        r_android_post = client.post(
            "/api/v1/conversations",
            headers={"Authorization": f"Bearer {android_tok}"},
            json={"title": "Android"},
        )
        assert r_android_post.status_code == 201

        admin_tok = create_admin_access_token("admin-1", "admin@example.com", role="admin")
        r_admin_put = client.put(
            "/api/v1/admin/ai/observability/thresholds",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={},
        )
        assert r_admin_put.status_code not in (401, 403)
