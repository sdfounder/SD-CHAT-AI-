import logging
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import (
    create_admin_access_token,
    create_user_access_token,
    generate_csrf_token,
    invalidate_user_profile_cache,
)
from app.main import app


TEST_JWT_SECRET = "unit-test-csrf-jwt-secret-32bytes-minimum!"
ALLOWED_ORIGIN = "http://localhost:3000"


def _fake_db(role: str = "user"):
    @contextmanager
    def _connect():
        conn = MagicMock()

        def _run(query, **kwargs):
            q = " ".join(query.split())
            if "FROM public.system_settings" in q:
                return []
            if "SELECT role, is_suspended FROM public.profiles" in q:
                return [(role, False)]
            if "admin_credentials" in q:
                return [(role, False, False)]
            if "FROM public.profiles" in q:
                return [(role, False, "free", "active", None, None, None)]
            return []

        conn.run.side_effect = _run
        yield conn

    return _connect


def test_csrf_post_cookie_missing_incorrect_and_wrong_sub_rejected_403(caplog):
    invalidate_user_profile_cache()
    with (
        patch("app.core.security.settings.supabase_jwt_secret", TEST_JWT_SECRET),
        patch("app.database.connection.db_manager.connect", _fake_db("user")),
    ):
        tok_u1 = create_user_access_token("user-1", "u1@example.com")
        tok_u1_old = create_user_access_token("user-1", "u1@example.com", expires_delta_days=29)
        tok_u2 = create_user_access_token("user-2", "u2@example.com")

        csrf_u1 = generate_csrf_token(tok_u1)
        csrf_u1_old = generate_csrf_token(tok_u1_old)
        csrf_u2 = generate_csrf_token(tok_u2)

        client = TestClient(app)
        client.cookies.set(settings.sd_chat_session_cookie_name, tok_u1)
        client.cookies.set(settings.sd_chat_csrf_cookie_name, csrf_u1)

        with caplog.at_level(logging.DEBUG):
            # 1. POST cookie sans jeton CSRF -> 403
            r1 = client.post("/api/v1/auth/sd-id/logout", headers={"Origin": ALLOWED_ORIGIN}, json={})
            assert r1.status_code == 403

            # 2. POST cookie avec jeton incorrect -> 403
            r2 = client.post(
                "/api/v1/auth/sd-id/logout",
                headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": "invalid.token"},
                json={},
            )
            assert r2.status_code == 403

            # 3a. Jeton CSRF associé à un autre sub -> 403
            client.cookies.set(settings.sd_chat_csrf_cookie_name, csrf_u2)
            r3 = client.post(
                "/api/v1/auth/sd-id/logout",
                headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf_u2},
                json={},
            )
            assert r3.status_code == 403

            # 3b. Jeton CSRF d'une ancienne session du même sub -> 403
            client.cookies.set(settings.sd_chat_csrf_cookie_name, csrf_u1_old)
            r4 = client.post(
                "/api/v1/auth/sd-id/logout",
                headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf_u1_old},
                json={},
            )
            assert r4.status_code == 403

        # 14. Aucun jeton CSRF divulgué dans les logs
        assert csrf_u1 not in caplog.text
        assert csrf_u2 not in caplog.text
        assert csrf_u1_old not in caplog.text


def test_csrf_origin_and_referer_enforcement_ignores_forwarded_headers():
    with patch("app.core.security.settings.supabase_jwt_secret", TEST_JWT_SECRET):
        tok = create_user_access_token("user-1", "u1@example.com")
        csrf = generate_csrf_token(tok)
        client = TestClient(app)
        client.cookies.set(settings.sd_chat_session_cookie_name, tok)
        client.cookies.set(settings.sd_chat_csrf_cookie_name, csrf)

        # 4. Origin étrangère -> 403
        r_foreign = client.post(
            "/api/v1/auth/sd-id/logout",
            headers={
                "Origin": "https://evil.example.com",
                "X-Forwarded-Host": "localhost:3000",
                "X-Forwarded-Proto": "http",
                "X-CSRF-Token": csrf,
            },
            json={},
        )
        assert r_foreign.status_code == 403

        # 5. Origin absente et Referer absent -> 403
        r_missing = client.post(
            "/api/v1/auth/sd-id/logout",
            headers={
                "X-Forwarded-Host": "localhost:3000",
                "X-CSRF-Token": csrf,
            },
            json={},
        )
        assert r_missing.status_code == 403

        # 6. Origin autorisée + jeton valide -> accepté et supprime sd_chat_csrf
        r_ok = client.post(
            "/api/v1/auth/sd-id/logout",
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf},
            json={},
        )
        assert r_ok.status_code == 200
        set_cookie_hdr = r_ok.headers.get("set-cookie", "")
        assert f"{settings.sd_chat_csrf_cookie_name}=" in set_cookie_hdr
        assert f"{settings.sd_chat_session_cookie_name}=" in set_cookie_hdr
        assert "Max-Age=0" in set_cookie_hdr


def test_csrf_bearer_valid_bypasses_csrf_and_invalid_bearer_with_cookie_rejected():
    invalidate_user_profile_cache()
    with (
        patch("app.core.security.settings.supabase_jwt_secret", TEST_JWT_SECRET),
        patch("app.database.connection.db_manager.connect", _fake_db("user")),
        patch("app.api.v1.endpoints.conversations.ChatRepository.delete_conversation", return_value=True),
    ):
        tok = create_user_access_token("user-1", "u1@example.com")
        client = TestClient(app)

        # 7. Bearer valide sans jeton CSRF -> accepté (204 DELETE)
        r_bearer = client.delete(
            "/api/v1/conversations/conv-1",
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r_bearer.status_code == 204

        # 8. Bearer invalide accompagné d'un cookie valide -> rejeté 401 (aucun fallback silencieux)
        client.cookies.set(settings.sd_chat_session_cookie_name, tok)
        r_bad_bearer = client.delete(
            "/api/v1/conversations/conv-1",
            headers={"Authorization": "Bearer invalid.jwt.token"},
        )
        assert r_bad_bearer.status_code == 401

        # Cookie CSRF seul sans session cookie ne permet jamais d'authentifier
        client.cookies.clear()
        client.cookies.set(settings.sd_chat_csrf_cookie_name, generate_csrf_token(tok))
        r_csrf_only = client.get("/api/v1/auth/sd-id/session")
        assert r_csrf_only.status_code == 401


def test_csrf_protects_put_patch_delete_and_admin_routes():
    invalidate_user_profile_cache()
    with (
        patch("app.core.security.settings.supabase_jwt_secret", TEST_JWT_SECRET),
        patch("app.database.connection.db_manager.connect", _fake_db("admin")),
        patch("app.api.v1.endpoints.conversations.ChatRepository.update_conversation", return_value={
            "id": "conv-1", "user_id": "admin-1", "title": "Updated", "model": "gemini-3.8-flash",
            "system_prompt": None, "is_archived": False, "is_pinned": False,
            "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z",
        }),
        patch("app.api.v1.endpoints.conversations.ChatRepository.delete_conversation", return_value=True),
    ):
        admin_tok = create_admin_access_token("admin-1", "admin@example.com", role="admin")
        csrf = generate_csrf_token(admin_tok)
        client = TestClient(app)
        client.cookies.set(settings.sd_chat_session_cookie_name, admin_tok)
        client.cookies.set(settings.sd_chat_csrf_cookie_name, csrf)

        # 9. PATCH et DELETE sans CSRF -> 403 ; avec CSRF -> 200/204
        assert client.patch("/api/v1/conversations/conv-1", headers={"Origin": ALLOWED_ORIGIN}, json={"title": "X"}).status_code == 403
        assert client.patch("/api/v1/conversations/conv-1", headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}, json={"title": "X"}).status_code == 200

        assert client.delete("/api/v1/conversations/conv-1", headers={"Origin": ALLOWED_ORIGIN}).status_code == 403
        assert client.delete("/api/v1/conversations/conv-1", headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}).status_code == 204

        # 10. PUT / PATCH admin protégés par CSRF (bloqués sans CSRF, passent le middleware CSRF avec token valide)
        assert client.put("/api/v1/admin/ai/observability/thresholds", headers={"Origin": ALLOWED_ORIGIN}, json={}).status_code == 403
        r_admin_put_ok = client.put("/api/v1/admin/ai/observability/thresholds", headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf}, json={})
        assert r_admin_put_ok.status_code not in (401, 403)
        r_admin_patch = client.patch("/api/v1/admin/ai/quotas", headers={"Origin": ALLOWED_ORIGIN}, json={})
        assert r_admin_patch.status_code == 403


def test_csrf_does_not_block_stripe_webhook_and_public_auth_routes():
    client = TestClient(app)

    # 12. Webhook Stripe non bloqué par CSRF (appelé sans Origin ni CSRF)
    with patch("app.api.v1.endpoints.billing.StripeService.handle_webhook_event", return_value={"status": "ok"}):
        r_webhook = client.post("/api/v1/billing/webhook", content=b"{}", headers={"stripe-signature": "t=1,v1=abc"})
        assert r_webhook.status_code == 200

    # 13. Login, signup et callback OAuth non bloqués par CSRF (même si un vieux cookie existe)
    client.cookies.set(settings.sd_chat_session_cookie_name, "stale.cookie.value")
    with patch("app.api.auth.AuthService.sign_in", return_value={"access_token": "ok"}):
        assert client.post("/api/v1/auth/login", json={"email": "a@b.com", "password": "pw"}).status_code == 200
    with patch("app.api.auth.AuthService.sign_up", return_value={"status": "ok"}):
        assert client.post("/api/v1/auth/signup", json={"email": "a@b.com", "password": "pw"}).status_code == 200
    with patch("app.core.sd_id_oidc.httpx.post", side_effect=Exception("mocked")):
        r_cb = client.post(
            "/api/v1/auth/sd-id/callback",
            json={"code": "c", "code_verifier": "v", "redirect_uri": "https://evil.com/cb", "nonce": "n"},
        )
        assert r_cb.status_code == 400
