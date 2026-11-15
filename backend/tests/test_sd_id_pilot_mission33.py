import base64
import hashlib
import time
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.sd_id_oidc import sd_id_oidc_client
from app.main import app
from app.services.auth_service import AuthService


def _generate_rsa_pair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    return private_key, public_key


def _make_jwks(public_key, kid: str = "test-kid-1"):
    numbers = public_key.public_numbers()

    def _b64_uint(n: int) -> str:
        raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return {
        "keys": [
            {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": kid,
                "n": _b64_uint(numbers.n),
                "e": _b64_uint(numbers.e),
            }
        ]
    }


def _sign_id_token(
    private_key,
    *,
    kid: str = "test-kid-1",
    iss: str = "https://account.sd-studios.com",
    aud: str = "sd_chat_ai",
    sub: str = "sub-sd-id-user-001",
    nonce: str = "nonce-123",
    exp_offset: int = 300,
    email: str = "user@sd-studios.com",
    name: str = "Sekou Test",
) -> str:
    now = int(time.time())
    payload = {
        "iss": iss,
        "aud": aud,
        "sub": sub,
        "exp": now + exp_offset,
        "iat": now,
        "nonce": nonce,
        "email": email,
        "name": name,
    }
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return jwt.encode(payload, pem, algorithm="RS256", headers={"kid": kid})


@pytest.fixture(autouse=True)
def _reset_oidc(monkeypatch):
    sd_id_oidc_client.clear_jwks_cache()
    monkeypatch.setattr(settings, "sd_id_issuer", "https://account.sd-studios.com")
    monkeypatch.setattr(settings, "sd_id_client_id", "sd_chat_ai")
    monkeypatch.setattr(settings, "sd_id_client_secret", "")
    monkeypatch.setattr(settings, "supabase_jwt_secret", "test_jwt_secret_32_bytes_minimum_value")
    yield
    sd_id_oidc_client.clear_jwks_cache()


def test_android_pkce_callback_success_and_preserves_existing_profile():
    priv, pub = _generate_rsa_pair()
    jwks = _make_jwks(pub)
    id_token = _sign_id_token(priv, sub="sub-existing-1", nonce="n-android-1")

    mock_conn = MagicMock()
    # Existing profile with conversations, role='user', tier='premium' (legitimate)
    mock_conn.run.side_effect = [
        [("legacy-profile-uuid-1", "old@example.com", "Ancien Nom", "user", "premium", "active", "SD-1234")],
        [],  # UPDATE profiles
        [],  # INSERT security_events
    ]

    @contextmanager
    def fake_connect():
        yield mock_conn

    client = TestClient(app)
    with (
        patch("app.core.sd_id_oidc.httpx.get") as mock_get,
        patch("app.core.sd_id_oidc.httpx.post") as mock_post,
        patch("app.database.connection.db_manager.connect", fake_connect),
    ):
        mock_get.return_value = MagicMock(status_code=200, json=lambda: jwks)
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: {"access_token": "sd_at_opaque", "id_token": id_token, "token_type": "Bearer"},
        )

        resp = client.post(
            "/api/v1/auth/sd-id/callback",
            json={
                "code": "auth-code-123",
                "code_verifier": "verifier-xyz",
                "redirect_uri": "sdchat://auth/callback",
                "nonce": "n-android-1",
            },
        )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert body["user"]["id"] == "legacy-profile-uuid-1"
    assert body["user"]["role"] == "user"
    assert body["user"]["tier"] == "premium"
    assert body["access_token"]


def test_new_sd_id_user_never_auto_promoted_admin_or_premium():
    priv, pub = _generate_rsa_pair()
    jwks = _make_jwks(pub)
    id_token = _sign_id_token(priv, sub="sub-brand-new", email="admin@sd.media", nonce="n-new")

    mock_conn = MagicMock()
    mock_conn.run.side_effect = [
        [],  # SELECT -> no existing profile
        [],  # ensure_user_profile INSERT
        [],  # UPDATE sd_id_sub
        [],  # INSERT security_events
    ]

    @contextmanager
    def fake_connect():
        yield mock_conn

    with (
        patch("app.core.sd_id_oidc.httpx.get") as mock_get,
        patch("app.core.sd_id_oidc.httpx.post") as mock_post,
        patch("app.database.connection.db_manager.connect", fake_connect),
    ):
        mock_get.return_value = MagicMock(status_code=200, json=lambda: jwks)
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: {"access_token": "sd_at_opaque", "id_token": id_token},
        )
        res = AuthService.exchange_sd_id_code(
            code="c1",
            code_verifier="v1",
            redirect_uri="sdchat://auth/callback",
            expected_nonce="n-new",
        )

    assert res["user"]["id"] == "sub-brand-new"
    assert res["user"]["role"] == "user"
    assert res["user"]["tier"] == "free"


def test_web_authorize_and_callback_sets_httponly_cookie_and_blocks_open_redirect():
    priv, pub = _generate_rsa_pair()
    jwks = _make_jwks(pub)

    client = TestClient(app)
    auth_resp = client.get(
        "/api/v1/auth/sd-id/authorize?return_to=https://evil.com/phish",
        follow_redirects=False,
    )
    assert auth_resp.status_code == 307
    location = auth_resp.headers["location"]
    assert location.startswith("https://account.sd-studios.com/oauth/authorize?")
    assert "code_challenge_method=S256" in location

    # Extract state and nonce from redirect location
    from urllib.parse import parse_qs, urlparse
    qs = parse_qs(urlparse(location).query)
    state = qs["state"][0]
    nonce = qs["nonce"][0]

    id_token = _sign_id_token(priv, sub="sub-web-1", nonce=nonce)

    mock_conn = MagicMock()
    mock_conn.run.side_effect = [
        [("sub-web-1", "web@sd-studios.com", "Web User", "user", "free", "active", "SD-WEB1")],
        [],
        [],
    ]

    @contextmanager
    def fake_connect():
        yield mock_conn

    with (
        patch("app.core.sd_id_oidc.httpx.get") as mock_get,
        patch("app.core.sd_id_oidc.httpx.post") as mock_post,
        patch("app.database.connection.db_manager.connect", fake_connect),
    ):
        mock_get.return_value = MagicMock(status_code=200, json=lambda: jwks)
        mock_post.return_value = MagicMock(
            status_code=200,
            json=lambda: {"access_token": "sd_at_web", "id_token": id_token},
        )
        cb_resp = client.get(
            f"/api/v1/auth/sd-id/web/callback?code=web-code-1&state={state}",
            follow_redirects=False,
        )

    assert cb_resp.status_code == 307
    # Open redirect was sanitized to "/" and no token is exposed in redirect URL
    assert cb_resp.headers["location"] == "/"
    assert "access_token" not in cb_resp.headers["location"]
    set_cookie = cb_resp.headers.get("set-cookie", "")
    assert "sd_chat_session=" in set_cookie
    assert "HttpOnly" in set_cookie or "httponly" in set_cookie.lower()


def test_web_callback_rejects_bad_csrf_state():
    client = TestClient(app)
    client.get("/api/v1/auth/sd-id/authorize", follow_redirects=False)
    cb_resp = client.get(
        "/api/v1/auth/sd-id/web/callback?code=c1&state=tampered-state",
        follow_redirects=False,
    )
    assert cb_resp.status_code == 400


def test_id_token_validation_rejects_expired_wrong_aud_wrong_iss_and_bad_nonce():
    priv, pub = _generate_rsa_pair()
    jwks = _make_jwks(pub)

    with patch("app.core.sd_id_oidc.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(status_code=200, json=lambda: jwks)

        expired = _sign_id_token(priv, exp_offset=-120)
        with pytest.raises(Exception) as e1:
            sd_id_oidc_client.verify_id_token(expired, expected_nonce="nonce-123")
        assert e1.value.status_code == 401

        wrong_aud = _sign_id_token(priv, aud="sd_media")
        with pytest.raises(Exception) as e2:
            sd_id_oidc_client.verify_id_token(wrong_aud, expected_nonce="nonce-123")
        assert e2.value.status_code == 401

        wrong_iss = _sign_id_token(priv, iss="https://evil.example.com")
        with pytest.raises(Exception) as e3:
            sd_id_oidc_client.verify_id_token(wrong_iss, expected_nonce="nonce-123")
        assert e3.value.status_code == 401

        bad_nonce = _sign_id_token(priv, nonce="actual-nonce")
        with pytest.raises(Exception) as e4:
            sd_id_oidc_client.verify_id_token(bad_nonce, expected_nonce="expected-nonce")
        assert e4.value.status_code == 401


def test_sd_id_unavailability_returns_503():
    import httpx
    client = TestClient(app)
    with patch("app.core.sd_id_oidc.httpx.post", side_effect=httpx.ConnectError("unreachable")):
        resp = client.post(
            "/api/v1/auth/sd-id/callback",
            json={
                "code": "c1",
                "code_verifier": "v1",
                "redirect_uri": "sdchat://auth/callback",
                "nonce": "test-nonce-1",
            },
        )
    assert resp.status_code == 503


def test_logout_clears_session_cookie_and_revokes_central_token():
    client = TestClient(app)
    with patch("app.core.sd_id_oidc.httpx.post") as mock_post:
        mock_post.return_value = MagicMock(status_code=200)
        resp = client.post("/api/v1/auth/sd-id/logout", json={"token": "sd_at_123"})
    assert resp.status_code == 200
    assert resp.json()["revoked_central"] is True
    assert "sd_chat_session=" in resp.headers.get("set-cookie", "")


def test_pkce_incorrect_and_disallowed_redirect_uri_rejected_400():
    client = TestClient(app)

    # 1. Disallowed redirect_uri
    resp_uri = client.post(
        "/api/v1/auth/sd-id/callback",
        json={
            "code": "c1",
            "code_verifier": "v1",
            "redirect_uri": "https://evil.com/steal",
            "nonce": "test-nonce-1",
        },
    )
    assert resp_uri.status_code == 400

    # 2. Incorrect PKCE code_verifier rejected by SD ID /oauth/token
    with patch("app.core.sd_id_oidc.httpx.post") as mock_post:
        mock_post.return_value = MagicMock(
            status_code=400,
            json=lambda: {
                "error": "invalid_grant",
                "error_description": "Le code_verifier PKCE est invalide.",
            },
        )
        resp_pkce = client.post(
            "/api/v1/auth/sd-id/callback",
            json={
                "code": "c1",
                "code_verifier": "wrong-verifier",
                "redirect_uri": "sdchat://auth/callback",
                "nonce": "test-nonce-1",
            },
        )
    assert resp_pkce.status_code == 400


def test_invalid_and_expired_session_cookie_rejected_401():
    client = TestClient(app)

    # 1. Invalid / tampered cookie
    client.cookies.set(settings.sd_chat_session_cookie_name, "tampered.jwt.token")
    resp_invalid = client.get("/api/v1/auth/sd-id/session")
    assert resp_invalid.status_code == 401

    # 2. Expired cookie
    expired_token = jwt.encode(
        {
            "sub": "u-exp-1",
            "email": "exp@sd-studios.com",
            "role": "user",
            "exp": int(time.time()) - 120,
            "iat": int(time.time()) - 400,
            "iss": "sd-chat-ai-backend",
            "aud": "authenticated",
        },
        settings.supabase_jwt_secret,
        algorithm="HS256",
    )
    client.cookies.set(settings.sd_chat_session_cookie_name, expired_token)
    resp_expired = client.get("/api/v1/auth/sd-id/session")
    assert resp_expired.status_code == 401


def test_double_linking_same_sub_is_idempotent_and_preserves_conversations():
    priv, pub = _generate_rsa_pair()
    jwks = _make_jwks(pub)
    id_token_1 = _sign_id_token(priv, sub="sub-repeat-1", nonce="n1")
    id_token_2 = _sign_id_token(priv, sub="sub-repeat-1", nonce="n2")

    mock_conn = MagicMock()
    # Both logins resolve the same historical profile UUID without creating duplicates
    mock_conn.run.side_effect = [
        [("legacy-conv-owner-99", "hist@sd-studios.com", "Historique", "user", "pro", "active", "SD-HIST")],
        [],
        [],
        [("legacy-conv-owner-99", "hist@sd-studios.com", "Historique", "user", "pro", "active", "SD-HIST")],
        [],
        [],
    ]

    @contextmanager
    def fake_connect():
        yield mock_conn

    with (
        patch("app.core.sd_id_oidc.httpx.get") as mock_get,
        patch("app.core.sd_id_oidc.httpx.post") as mock_post,
        patch("app.database.connection.db_manager.connect", fake_connect),
    ):
        mock_get.return_value = MagicMock(status_code=200, json=lambda: jwks)
        mock_post.side_effect = [
            MagicMock(status_code=200, json=lambda: {"access_token": "at1", "id_token": id_token_1}),
            MagicMock(status_code=200, json=lambda: {"access_token": "at2", "id_token": id_token_2}),
        ]
        res1 = AuthService.exchange_sd_id_code("c1", "v1", "sdchat://auth/callback", expected_nonce="n1")
        res2 = AuthService.exchange_sd_id_code("c2", "v2", "sdchat://auth/callback", expected_nonce="n2")

    assert res1["user"]["id"] == "legacy-conv-owner-99"
    assert res2["user"]["id"] == "legacy-conv-owner-99"
    assert res1["user"]["tier"] == "pro"
    assert res2["user"]["tier"] == "pro"
    # Verify decoded access_token sub points to the exact same historical user_id (conversations owner)
    decoded = jwt.decode(res2["access_token"], settings.supabase_jwt_secret, algorithms=["HS256"], audience="authenticated")
    assert decoded["sub"] == "legacy-conv-owner-99"


def test_r6_id_token_rejects_missing_or_unknown_kid_and_enforces_nonce():
    priv, pub = _generate_rsa_pair()
    jwks = _make_jwks(pub, kid="valid-kid-1")
    pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    now = int(time.time())
    payload = {
        "iss": "https://account.sd-studios.com",
        "aud": "sd_chat_ai",
        "sub": "sub-r6-test",
        "exp": now + 300,
        "iat": now,
        "nonce": "valid-nonce-r6",
    }
    token_without_kid = jwt.encode(payload, pem, algorithm="RS256")
    token_unknown_kid = jwt.encode(payload, pem, algorithm="RS256", headers={"kid": "unknown-kid"})
    token_valid = jwt.encode(payload, pem, algorithm="RS256", headers={"kid": "valid-kid-1"})

    with patch("app.core.sd_id_oidc.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(status_code=200, json=lambda: jwks)

        # 1. ID Token sans kid rejeté (401)
        with pytest.raises(Exception) as e_no_kid:
            sd_id_oidc_client.verify_id_token(token_without_kid, expected_nonce="valid-nonce-r6")
        assert e_no_kid.value.status_code == 401

        # 2. ID Token avec kid inconnu rejeté (401)
        with pytest.raises(Exception) as e_unk_kid:
            sd_id_oidc_client.verify_id_token(token_unknown_kid, expected_nonce="valid-nonce-r6")
        assert e_unk_kid.value.status_code == 401

        # 3. Nonce absent/vide rejeté (401)
        with pytest.raises(Exception) as e_empty_nonce:
            sd_id_oidc_client.verify_id_token(token_valid, expected_nonce="   ")
        assert e_empty_nonce.value.status_code == 401

        # 4. Nonce valide + kid valide accepté
        claims = sd_id_oidc_client.verify_id_token(token_valid, expected_nonce="valid-nonce-r6")
        assert claims["sub"] == "sub-r6-test"


def test_r6_mobile_callback_rejects_missing_or_empty_nonce():
    client = TestClient(app)
    resp_missing = client.post(
        "/api/v1/auth/sd-id/callback",
        json={
            "code": "c1",
            "code_verifier": "v1",
            "redirect_uri": "sdchat://auth/callback",
        },
    )
    assert resp_missing.status_code == 422

    resp_empty = client.post(
        "/api/v1/auth/sd-id/callback",
        json={
            "code": "c1",
            "code_verifier": "v1",
            "redirect_uri": "sdchat://auth/callback",
            "nonce": "   ",
        },
    )
    assert resp_empty.status_code == 422


def test_r3_web_callback_deletes_tx_cookie_on_invalid_state_and_exchange_error():
    client = TestClient(app)

    # 1. Initiate /authorize to obtain a valid signed sd_id_tx cookie
    auth_resp = client.get("/api/v1/auth/sd-id/authorize?return_to=/", follow_redirects=False)
    assert auth_resp.status_code == 307
    tx_cookie = auth_resp.cookies.get(settings.sd_id_tx_cookie_name)
    assert tx_cookie

    # 2. Invalid state -> 400 AND sd_id_tx deleted
    client.cookies.set(settings.sd_id_tx_cookie_name, tx_cookie)
    bad_state_resp = client.get(
        "/api/v1/auth/sd-id/web/callback?code=c1&state=wrong-state",
        follow_redirects=False,
    )
    assert bad_state_resp.status_code == 400
    set_cookie_bad = bad_state_resp.headers.get("set-cookie", "")
    assert f"{settings.sd_id_tx_cookie_name}=" in set_cookie_bad
    assert "Max-Age=0" in set_cookie_bad

    # 3. Code exchange error -> 400 preserved AND sd_id_tx deleted
    from urllib.parse import parse_qs, urlparse
    valid_state = parse_qs(urlparse(auth_resp.headers["location"]).query)["state"][0]
    client.cookies.set(settings.sd_id_tx_cookie_name, tx_cookie)
    with patch("app.core.sd_id_oidc.httpx.post") as mock_post:
        mock_post.return_value = MagicMock(
            status_code=400,
            json=lambda: {"error": "invalid_grant", "error_description": "Code expiré"},
        )
        err_resp = client.get(
            f"/api/v1/auth/sd-id/web/callback?code=expired-code&state={valid_state}",
            follow_redirects=False,
        )
    assert err_resp.status_code == 400
    set_cookie_err = err_resp.headers.get("set-cookie", "")
    assert f"{settings.sd_id_tx_cookie_name}=" in set_cookie_err
    assert "Max-Age=0" in set_cookie_err


def test_r3_web_callback_deletes_tx_cookie_on_unexpected_exception():
    from urllib.parse import parse_qs, urlparse

    client = TestClient(app)
    auth_resp = client.get("/api/v1/auth/sd-id/authorize?return_to=/", follow_redirects=False)
    assert auth_resp.status_code == 307
    tx_cookie = auth_resp.cookies.get(settings.sd_id_tx_cookie_name)
    assert tx_cookie
    valid_state = parse_qs(urlparse(auth_resp.headers["location"]).query)["state"][0]

    client.cookies.set(settings.sd_id_tx_cookie_name, tx_cookie)
    with patch(
        "app.services.auth_service.AuthService.exchange_sd_id_code",
        side_effect=RuntimeError("secret_internal_db_error"),
    ):
        resp = client.get(
            f"/api/v1/auth/sd-id/web/callback?code=c1&state={valid_state}",
            follow_redirects=False,
        )

    assert resp.status_code == 500
    assert resp.json() == {"detail": "Erreur interne lors de l'authentification SD ID."}
    assert "secret_internal_db_error" not in resp.text
    set_cookie_500 = resp.headers.get("set-cookie", "")
    assert f"{settings.sd_id_tx_cookie_name}=" in set_cookie_500
    assert "Max-Age=0" in set_cookie_500
