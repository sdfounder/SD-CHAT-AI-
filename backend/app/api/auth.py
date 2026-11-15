import logging
import secrets
import time
from typing import Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.core.sd_id_oidc import sd_id_oidc_client
from app.core.security import (
    AuthenticatedUser,
    _extract_request_origin,
    _get_allowed_csrf_origins,
    generate_csrf_token,
    get_current_user,
)
from app.services.auth_service import AuthService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


def _is_secure_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return proto == "https" or settings.environment == "production"


def _set_session_cookie(response: Response, token: str, secure: bool) -> None:
    response.set_cookie(
        key=settings.sd_chat_session_cookie_name,
        value=token,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=30 * 24 * 3600,
        path="/",
    )
    csrf_token = generate_csrf_token(token)
    response.set_cookie(
        key=settings.sd_chat_csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite="lax",
        max_age=30 * 24 * 3600,
        path="/",
    )


class SignUpRequest(BaseModel):
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


@router.post("/signup")
def signup(data: SignUpRequest):
    return AuthService.sign_up(data.email, data.password)


@router.post("/login")
def login(data: LoginRequest):
    return AuthService.sign_in(data.email, data.password)


class SdIdExchangeRequest(BaseModel):
    code: str
    code_verifier: str
    redirect_uri: str = "sdchat://auth/callback"
    nonce: str = Field(..., min_length=1)

    @field_validator("nonce")
    @classmethod
    def _validate_nonce_not_blank(cls, value: str) -> str:
        clean = value.strip()
        if not clean:
            raise ValueError("Le paramètre nonce est obligatoire et ne peut pas être vide.")
        return clean


class SdIdLogoutRequest(BaseModel):
    token: Optional[str] = None


@router.post("/sd-id/callback")
def sso_sd_id_callback(
    data: SdIdExchangeRequest,
    request: Request,
    response: Response,
):
    """
    Endpoint officiel d'échange de code OAuth 2.1 PKCE pour 'Sign in with SD ID' (Android & Web).
    Échange le code auprès de SD-ACCOUNT, vérifie l'id_token via JWKS et émet la session locale.
    """
    result = AuthService.exchange_sd_id_code(
        code=data.code,
        code_verifier=data.code_verifier,
        redirect_uri=data.redirect_uri,
        expected_nonce=data.nonce,
    )
    _set_session_cookie(response, result["access_token"], _is_secure_request(request))
    return result


@router.get("/sd-id/authorize")
def sso_sd_id_authorize(
    request: Request,
    return_to: Optional[str] = Query(default="/"),
    mode: str = Query(default="login"),
    lang: str = Query(default="fr"),
):
    """Initie le flux Web OAuth 2.1 + PKCE S256 côté serveur (aucun secret exposé au navigateur)."""
    safe_return = sd_id_oidc_client.sanitize_return_to(return_to, default="/")
    verifier, challenge = sd_id_oidc_client.generate_pkce_pair()
    state = sd_id_oidc_client.generate_random_token(24)
    nonce = sd_id_oidc_client.generate_random_token(24)

    base_url = str(request.base_url).rstrip("/")
    callback_uri = f"{base_url}/api/v1/auth/sd-id/web/callback"
    if callback_uri not in settings.sd_id_allowed_redirect_uris:
        callback_uri = next(
            (u for u in settings.sd_id_allowed_redirect_uris if u.startswith("http")),
            callback_uri,
        )

    tx_cookie = AuthService.sign_tx_payload(
        {
            "state": state,
            "nonce": nonce,
            "code_verifier": verifier,
            "redirect_uri": callback_uri,
            "return_to": safe_return,
            "exp": time.time() + 600,
        }
    )

    params = {
        "client_id": settings.sd_id_client_id,
        "redirect_uri": callback_uri,
        "response_type": "code",
        "scope": "openid profile email",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "lang": "en" if lang == "en" else "fr",
    }
    if mode == "register":
        params["prompt"] = "create"

    authorize_url = f"{sd_id_oidc_client.issuer}/oauth/authorize?{urlencode(params)}"
    resp = RedirectResponse(url=authorize_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    resp.set_cookie(
        key=settings.sd_id_tx_cookie_name,
        value=tx_cookie,
        httponly=True,
        secure=_is_secure_request(request),
        samesite="lax",
        max_age=600,
        path="/",
    )
    return resp


@router.get("/sd-id/web/callback")
def sso_sd_id_web_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
):
    """Callback Web OAuth 2.1 : valide CSRF state + PKCE, pose le cookie HttpOnly et redirige proprement."""
    secure_cookie = _is_secure_request(request)

    def _delete_tx_cookie(resp: Response) -> None:
        resp.delete_cookie(
            settings.sd_id_tx_cookie_name,
            path="/",
            httponly=True,
            secure=secure_cookie,
            samesite="lax",
        )

    try:
        tx_raw = request.cookies.get(settings.sd_id_tx_cookie_name)
        tx = AuthService.verify_tx_payload(tx_raw)

        if not tx:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Transaction OAuth SD ID expirée ou invalide.",
            )

        if error:
            target = sd_id_oidc_client.sanitize_return_to(tx.get("return_to"), default="/")
            sep = "&" if "?" in target else "?"
            resp = RedirectResponse(url=f"{target}{sep}auth_error={error}", status_code=status.HTTP_307_TEMPORARY_REDIRECT)
            _delete_tx_cookie(resp)
            return resp

        expected_state = str(tx.get("state") or "")
        if not state or not expected_state or not secrets.compare_digest(state, expected_state):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Échec de validation CSRF (state invalide).",
            )

        if not code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Code d'autorisation manquant.",
            )

        result = AuthService.exchange_sd_id_code(
            code=code,
            code_verifier=str(tx["code_verifier"]),
            redirect_uri=str(tx["redirect_uri"]),
            expected_nonce=tx.get("nonce"),
        )

        safe_return = sd_id_oidc_client.sanitize_return_to(tx.get("return_to"), default="/")
        resp = RedirectResponse(url=safe_return, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
        _delete_tx_cookie(resp)
        _set_session_cookie(resp, result["access_token"], secure_cookie)
        return resp
    except HTTPException as exc:
        err_resp = JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        )
        _delete_tx_cookie(err_resp)
        return err_resp
    except Exception as exc:
        logger.error("Erreur inattendue lors du callback Web SD ID: %s", type(exc).__name__)
        err_resp = JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Erreur interne lors de l'authentification SD ID."},
        )
        _delete_tx_cookie(err_resp)
        return err_resp


@router.get("/sd-id/session")
def sso_sd_id_session(
    request: Request,
    response: Response,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    """Vérifie la session active (cookie HttpOnly Web ou Bearer Android) et fournit un jeton CSRF sans exposer le JWT."""
    auth_header = request.headers.get("authorization")
    cookie_token = request.cookies.get(settings.sd_chat_session_cookie_name)
    payload = {
        "authenticated": True,
        "user": {
            "id": current_user.id,
            "email": current_user.email,
            "full_name": current_user.full_name,
            "role": current_user.role,
            "tier": current_user.tier,
        },
    }
    if not auth_header and cookie_token:
        request_origin = _extract_request_origin(request)
        if not request_origin or request_origin not in _get_allowed_csrf_origins():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origine non autorisée.",
            )
        csrf_token = generate_csrf_token(cookie_token)
        response.set_cookie(
            key=settings.sd_chat_csrf_cookie_name,
            value=csrf_token,
            httponly=False,
            secure=_is_secure_request(request),
            samesite="lax",
            max_age=30 * 24 * 3600,
            path="/",
        )
        payload["csrf_token"] = csrf_token
    return payload


@router.post("/sd-id/logout")
def sso_sd_id_logout(
    request: Request,
    response: Response,
    data: Optional[SdIdLogoutRequest] = None,
):
    """Déconnexion locale (suppression cookie HttpOnly et CSRF) + révocation centrale best-effort SD ID."""
    revoked = False
    if data and data.token:
        revoked = sd_id_oidc_client.revoke_token(data.token)
    secure_cookie = _is_secure_request(request)
    response.delete_cookie(
        settings.sd_chat_session_cookie_name,
        path="/",
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
    )
    response.delete_cookie(
        settings.sd_chat_csrf_cookie_name,
        path="/",
        httponly=False,
        secure=secure_cookie,
        samesite="lax",
    )
    return {"status": "success", "revoked_central": revoked}
