import base64
import hashlib
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException
from app.services.auth_service import AuthService
from app.core.security import decode_supabase_jwt


def test_pkce_derivation_python():
    """Vérifie la dérivation S256 conforme au standard RFC 7636."""
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    verifier_hash = hashlib.sha256(verifier.encode("utf-8")).digest()
    derived = base64.urlsafe_b64encode(verifier_hash).decode("utf-8").replace("=", "")
    assert derived == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_exchange_sd_id_code_invalid_code(monkeypatch):
    """Vérifie le rejet d'un code inconnu."""
    mock_conn = MagicMock()
    mock_conn.run.return_value = []
    mock_db = MagicMock()
    mock_db.connect.return_value.__enter__.return_value = mock_conn
    monkeypatch.setattr("app.database.connection.db_manager", mock_db)

    with pytest.raises(HTTPException) as exc:
        AuthService.exchange_sd_id_code(
            code="invalid_code",
            code_verifier="any_verifier",
            redirect_uri="sdchat://auth/callback",
        )
    assert exc.value.status_code == 400
    assert "invalide ou introuvable" in exc.value.detail


def test_exchange_sd_id_code_replay_protection(monkeypatch):
    """Vérifie qu'un code déjà utilisé (used=True) est immédiatement rejeté."""
    mock_conn = MagicMock()
    # auth_id, user_id, client_id, scopes, stored_code, stored_redirect, expires_at, used, code_challenge, code_challenge_method
    mock_conn.run.return_value = [
        (
            "aid-1",
            "u-123",
            "sd_chat_ai",
            ["sd_identity"],
            "code-1",
            "sdchat://auth/callback",
            datetime.now(timezone.utc) + timedelta(minutes=5),
            True,  # used = True
            "challenge-xyz",
            "S256",
        )
    ]
    mock_db = MagicMock()
    mock_db.connect.return_value.__enter__.return_value = mock_conn
    monkeypatch.setattr("app.database.connection.db_manager", mock_db)

    with pytest.raises(HTTPException) as exc:
        AuthService.exchange_sd_id_code(
            code="code-1",
            code_verifier="any_verifier",
            redirect_uri="sdchat://auth/callback",
        )
    assert exc.value.status_code == 400
    assert "déjà été utilisé" in exc.value.detail


def test_exchange_sd_id_code_expired(monkeypatch):
    """Vérifie qu'un code expiré est refusé."""
    mock_conn = MagicMock()
    mock_conn.run.return_value = [
        (
            "aid-1",
            "u-123",
            "sd_chat_ai",
            ["sd_identity"],
            "code-1",
            "sdchat://auth/callback",
            datetime.now(timezone.utc) - timedelta(minutes=1),  # Expiré
            False,
            "challenge-xyz",
            "S256",
        )
    ]
    mock_db = MagicMock()
    mock_db.connect.return_value.__enter__.return_value = mock_conn
    monkeypatch.setattr("app.database.connection.db_manager", mock_db)

    with pytest.raises(HTTPException) as exc:
        AuthService.exchange_sd_id_code(
            code="code-1",
            code_verifier="any_verifier",
            redirect_uri="sdchat://auth/callback",
        )
    assert exc.value.status_code == 400
    assert "a expiré" in exc.value.detail


def test_exchange_sd_id_code_redirect_uri_mismatch(monkeypatch):
    """Vérifie que la redirect_uri doit correspondre exactement."""
    mock_conn = MagicMock()
    mock_conn.run.return_value = [
        (
            "aid-1",
            "u-123",
            "sd_chat_ai",
            ["sd_identity"],
            "code-1",
            "sdchat://auth/callback",
            datetime.now(timezone.utc) + timedelta(minutes=5),
            False,
            "challenge-xyz",
            "S256",
        )
    ]
    mock_db = MagicMock()
    mock_db.connect.return_value.__enter__.return_value = mock_conn
    monkeypatch.setattr("app.database.connection.db_manager", mock_db)

    with pytest.raises(HTTPException) as exc:
        AuthService.exchange_sd_id_code(
            code="code-1",
            code_verifier="any_verifier",
            redirect_uri="https://malicious.com/callback",
        )
    assert exc.value.status_code == 400
    assert "L'URI de redirection ne correspond pas" in exc.value.detail


def test_exchange_sd_id_code_invalid_pkce(monkeypatch):
    """Vérifie l'échec cryptographique si le code_verifier est faux."""
    verifier = "my-valid-code-verifier-with-high-entropy-1234567890"
    correct_challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("utf-8")).digest()).decode("utf-8").replace("=", "")

    mock_conn = MagicMock()
    mock_conn.run.return_value = [
        (
            "aid-1",
            "u-123",
            "sd_chat_ai",
            ["sd_identity"],
            "code-1",
            "sdchat://auth/callback",
            datetime.now(timezone.utc) + timedelta(minutes=5),
            False,
            correct_challenge,
            "S256",
        )
    ]
    mock_db = MagicMock()
    mock_db.connect.return_value.__enter__.return_value = mock_conn
    monkeypatch.setattr("app.database.connection.db_manager", mock_db)

    with pytest.raises(HTTPException) as exc:
        AuthService.exchange_sd_id_code(
            code="code-1",
            code_verifier="wrong-verifier",
            redirect_uri="sdchat://auth/callback",
        )
    assert exc.value.status_code == 400
    assert "code_verifier incorrect" in exc.value.detail


def test_exchange_sd_id_code_success(monkeypatch):
    """Vérifie l'échange complet avec succès et émission du jeton JWT."""
    verifier = "my-valid-code-verifier-with-high-entropy-1234567890"
    correct_challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("utf-8")).digest()).decode("utf-8").replace("=", "")

    mock_conn = MagicMock()
    # Première query : oauth_authorizations
    # Deuxième query : update used
    # Troisième query : profile lookup
    # Quatrième query : ensure_user_profile
    mock_conn.run.side_effect = [
        [
            (
                "aid-1",
                "00000000-0000-0000-0000-000000000042",
                "sd_chat_ai",
                ["sd_identity", "sd_profile", "sd_email"],
                "code-1",
                "sdchat://auth/callback",
                datetime.now(timezone.utc) + timedelta(minutes=5),
                False,
                correct_challenge,
                "S256",
            )
        ],
        None, # update used
        [
            (
                "00000000-0000-0000-0000-000000000042",
                "founder@sd.eco",
                "Sekou Diaby",
                "https://avatar.sd.eco/founder.png",
                "SD-88888888",
                "owner",
                "ultimate",
            )
        ],
        [(1,)], # count admin for ensure_user_profile
        None,   # insert profiles
        None,   # audit event
    ]

    mock_db = MagicMock()
    mock_db.connect.return_value.__enter__.return_value = mock_conn
    monkeypatch.setattr("app.database.connection.db_manager", mock_db)

    result = AuthService.exchange_sd_id_code(
        code="code-1",
        code_verifier=verifier,
        redirect_uri="sdchat://auth/callback",
    )

    assert result["status"] == "success"
    assert "access_token" in result
    assert result["user"]["email"] == "founder@sd.eco"
    assert result["user"]["sd_id"] == "SD-88888888"

    # Vérification que le token émis est validé par decode_supabase_jwt
    token = result["access_token"]
    payload = decode_supabase_jwt(token)
    assert payload["sub"] == "00000000-0000-0000-0000-000000000042"
    assert payload["iss"] == "sd-chat-ai-backend"
