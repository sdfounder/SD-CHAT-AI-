import base64
import hashlib
import logging
import secrets
import time
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx
import jwt
from fastapi import HTTPException, status

from app.core.config import settings

logger = logging.getLogger(__name__)


class SDIDUnavailableError(HTTPException):
    def __init__(self, detail: str = "Service d'identité SD ID temporairement indisponible."):
        super().__init__(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=detail)


class SDIDTokenError(HTTPException):
    def __init__(self, detail: str = "Jeton SD ID invalide."):
        super().__init__(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


class SDIDOIDCClient:
    """Client OAuth 2.1 / OIDC (PKCE S256 + JWKS RS256) pour SD ID (SD-ACCOUNT)."""

    def __init__(self) -> None:
        self._jwks_cache: Optional[jwt.PyJWKSet] = None
        self._jwks_fetched_at: float = 0.0
        self._last_forced_refresh: float = 0.0

    @property
    def issuer(self) -> str:
        return settings.sd_id_issuer.rstrip("/")

    def clear_jwks_cache(self) -> None:
        self._jwks_cache = None
        self._jwks_fetched_at = 0.0
        self._last_forced_refresh = 0.0

    def validate_redirect_uri(self, redirect_uri: str) -> str:
        clean = (redirect_uri or "").strip()
        if not clean or clean not in settings.sd_id_allowed_redirect_uris:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="URI de redirection OAuth non autorisée.",
            )
        return clean

    @staticmethod
    def sanitize_return_to(return_to: Optional[str], default: str = "/") -> str:
        """Empêche les redirections ouvertes (Open Redirects)."""
        if not return_to:
            return default
        candidate = return_to.strip()
        if candidate.startswith("/") and not candidate.startswith("//") and not candidate.startswith("/\\"):
            return candidate
        try:
            parsed = urlparse(candidate)
            origin = f"{parsed.scheme}://{parsed.netloc}"
            if parsed.scheme in ("http", "https") and origin in settings.cors_origins:
                return candidate
        except Exception:
            pass
        return default

    @staticmethod
    def generate_pkce_pair() -> tuple[str, str]:
        verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode("ascii").rstrip("=")
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
        return verifier, challenge

    @staticmethod
    def generate_random_token(n_bytes: int = 32) -> str:
        return base64.urlsafe_b64encode(secrets.token_bytes(n_bytes)).decode("ascii").rstrip("=")

    def _get_jwks(self, force_refresh: bool = False) -> jwt.PyJWKSet:
        now = time.time()
        ttl = max(60, int(settings.sd_id_jwks_cache_ttl))
        if (
            not force_refresh
            and self._jwks_cache is not None
            and (now - self._jwks_fetched_at) < ttl
        ):
            return self._jwks_cache

        if force_refresh and (now - self._last_forced_refresh) < 10:
            if self._jwks_cache is not None:
                return self._jwks_cache

        jwks_url = f"{self.issuer}/jwks.json"
        try:
            resp = httpx.get(jwks_url, timeout=8.0)
            resp.raise_for_status()
            data = resp.json()
            jwk_set = jwt.PyJWKSet.from_dict(data)
            self._jwks_cache = jwk_set
            self._jwks_fetched_at = now
            if force_refresh:
                self._last_forced_refresh = now
            return jwk_set
        except httpx.HTTPError as exc:
            logger.warning("Erreur récupération JWKS SD ID (%s): %s", jwks_url, type(exc).__name__)
            if self._jwks_cache is not None:
                return self._jwks_cache
            raise SDIDUnavailableError("Impossible de joindre le service de clés SD ID (JWKS).")
        except Exception as exc:
            logger.warning("JWKS SD ID invalide: %s", type(exc).__name__)
            raise SDIDUnavailableError("Réponse JWKS SD ID invalide.")

    def verify_id_token(
        self,
        id_token: str,
        expected_nonce: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not id_token or "." not in id_token:
            raise SDIDTokenError("id_token SD ID manquant ou malformé.")

        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.PyJWTError:
            raise SDIDTokenError("En-tête JWT SD ID invalide.")

        if header.get("alg") != "RS256":
            raise SDIDTokenError("Algorithme JWT SD ID non autorisé (RS256 requis).")

        kid = str(header.get("kid") or "").strip()
        if not kid:
            raise SDIDTokenError("Identifiant de clé (kid) absent de l'en-tête JWT SD ID.")

        jwk_set = self._get_jwks(force_refresh=False)

        signing_key = None
        for key in jwk_set.keys:
            if key.key_id == kid:
                signing_key = key
                break
        if signing_key is None:
            jwk_set = self._get_jwks(force_refresh=True)
            for key in jwk_set.keys:
                if key.key_id == kid:
                    signing_key = key
                    break

        if signing_key is None:
            raise SDIDTokenError("Clé de signature SD ID (kid) introuvable.")

        try:
            claims = jwt.decode(
                id_token,
                signing_key.key,
                algorithms=["RS256"],
                audience=settings.sd_id_client_id,
                issuer=self.issuer,
                leeway=30,
                options={
                    "require": ["iss", "sub", "aud", "exp"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_aud": True,
                    "verify_iss": True,
                },
            )
        except jwt.ExpiredSignatureError:
            raise SDIDTokenError("Jeton d'identité SD ID expiré.")
        except jwt.InvalidAudienceError:
            raise SDIDTokenError("Audience (aud) du jeton SD ID invalide.")
        except jwt.InvalidIssuerError:
            raise SDIDTokenError("Émetteur (iss) du jeton SD ID invalide.")
        except jwt.PyJWTError:
            raise SDIDTokenError("Signature ou structure du jeton SD ID invalide.")

        sub = str(claims.get("sub") or "").strip()
        if not sub:
            raise SDIDTokenError("Identifiant sujet (sub) absent du jeton SD ID.")

        clean_expected_nonce = str(expected_nonce or "").strip()
        if not clean_expected_nonce:
            raise SDIDTokenError("Paramètre nonce SD ID requis.")

        token_nonce = claims.get("nonce")
        if not token_nonce or not secrets.compare_digest(str(token_nonce), clean_expected_nonce):
            raise SDIDTokenError("Paramètre nonce SD ID invalide.")

        return claims

    def exchange_code(
        self,
        code: str,
        code_verifier: str,
        redirect_uri: str,
    ) -> Dict[str, Any]:
        clean_redirect = self.validate_redirect_uri(redirect_uri)
        clean_code = (code or "").strip()
        clean_verifier = (code_verifier or "").strip()

        if not clean_code or not clean_verifier:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Paramètres code et code_verifier requis.",
            )

        payload: Dict[str, str] = {
            "grant_type": "authorization_code",
            "code": clean_code,
            "redirect_uri": clean_redirect,
            "client_id": settings.sd_id_client_id,
            "code_verifier": clean_verifier,
        }
        if settings.sd_id_client_secret:
            payload["client_secret"] = settings.sd_id_client_secret

        token_url = f"{self.issuer}/oauth/token"
        try:
            resp = httpx.post(
                token_url,
                data=payload,
                headers={"Accept": "application/json"},
                timeout=10.0,
            )
        except httpx.RequestError as exc:
            logger.warning("SD ID /oauth/token inaccessible: %s", type(exc).__name__)
            raise SDIDUnavailableError()

        if resp.status_code >= 500:
            raise SDIDUnavailableError()

        try:
            body = resp.json()
        except Exception:
            body = {}

        if resp.status_code != 200:
            err_msg = body.get("error_description") or body.get("error") or "Échange OAuth SD ID refusé."
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(err_msg),
            )

        return body

    def revoke_token(self, token: str) -> bool:
        clean_token = (token or "").strip()
        if not clean_token:
            return False

        payload: Dict[str, str] = {
            "token": clean_token,
            "client_id": settings.sd_id_client_id,
        }
        if settings.sd_id_client_secret:
            payload["client_secret"] = settings.sd_id_client_secret

        try:
            resp = httpx.post(
                f"{self.issuer}/oauth/revoke",
                data=payload,
                headers={"Accept": "application/json"},
                timeout=8.0,
            )
            return resp.status_code in (200, 204)
        except httpx.RequestError:
            return False


sd_id_oidc_client = SDIDOIDCClient()
