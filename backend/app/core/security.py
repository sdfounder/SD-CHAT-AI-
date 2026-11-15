import hashlib
import hmac
import logging
import secrets
import time
from typing import Optional, Dict, Any
from urllib.parse import urlparse
import jwt
from pydantic import BaseModel
from fastapi import HTTPException, status, Header, Depends, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings

logger = logging.getLogger(__name__)


class AuthenticatedUser(BaseModel):
    id: str
    email: Optional[str] = None
    role: str = "user"
    tier: str = "free"
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None


# Cache local des profils utilisateurs
_user_profile_cache: Dict[str, Any] = {}

# Client JWKS Supabase pour vérification cryptographique des jetons asymétriques (ES256/RS256)
_jwks_client: Optional[jwt.PyJWKClient] = None

def get_jwks_client() -> Optional[jwt.PyJWKClient]:
    global _jwks_client
    if _jwks_client is None and settings.supabase_url:
        try:
            jwks_url = f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
            _jwks_client = jwt.PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=3600)
        except Exception as e:
            logger.warning("Impossible d'initialiser le client JWKS Supabase: %s", e)
    return _jwks_client


def decode_supabase_jwt(token: str) -> Dict[str, Any]:
    """
    Décode et valide cryptographiquement un jeton JWT Supabase :
    1. Validation dev explicite si environnement dev
    2. Validation asymétrique via JWKS Supabase officiel (ES256/RS256)
    3. Validation symétrique via secret Supabase (HS256)
    """
    # Mode développement / tests : support de tokens de dev explicites
    if settings.environment == "development":
        if token.startswith("dev-token-") or token.startswith("fake-token-"):
            user_id = token.replace("dev-token-", "").replace("fake-token-", "")
            return {
                "sub": user_id,
                "email": f"{user_id}@sd-chat.ai",
                "role": "authenticated",
            }

    # 1. Tentative de validation asymétrique via JWKS Supabase
    jwks = get_jwks_client()
    if jwks:
        try:
            signing_key = jwks.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=["ES256", "RS256"],
                options={"verify_aud": False}
            )
            return payload
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Jeton d'authentification expiré",
            )
        except Exception:
            # Si échec JWKS, tester via secret symétrique ci-dessous
            pass

    # 2. Tentative avec secret JWT symétrique (HS256)
    secrets_to_try = []
    if settings.supabase_jwt_secret and settings.supabase_jwt_secret != "placeholder-jwt-secret":
        secrets_to_try.append(settings.supabase_jwt_secret)
    if settings.environment == "development":
        fallback_sec = "super-secret-jwt-token-sd-dev-2026"
        if fallback_sec not in secrets_to_try:
            secrets_to_try.append(fallback_sec)

    for sec in secrets_to_try:
        try:
            return jwt.decode(
                token,
                sec,
                algorithms=["HS256"],
                options={"verify_aud": False}
            )
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Jeton d'authentification expiré",
            )
        except jwt.InvalidSignatureError:
            continue
        except Exception as e:
            logger.debug("Tentative validation JWT HS256: %s", str(e))
            continue

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Jeton d'authentification invalide ou signature non reconnue",
    )



def invalidate_user_profile_cache(user_id: Optional[str] = None) -> None:
    """Invalide le cache local de profil utilisateur."""
    global _user_profile_cache
    if user_id:
        _user_profile_cache.pop(str(user_id), None)
    else:
        _user_profile_cache.clear()


async def get_current_user(
    request: Request = None,
    authorization: Optional[str] = Header(None),
) -> AuthenticatedUser:
    """
    Dépendance FastAPI pour extraire l'utilisateur courant depuis l'en-tête Authorization
    ou depuis le cookie HttpOnly de session Web (sd_chat_session).
    """
    token: Optional[str] = None
    if authorization:
        parts = authorization.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Format du jeton invalide (doit être 'Bearer <token>')",
            )
        token = parts[1]
    elif request is not None:
        cookie_token = request.cookies.get(settings.sd_chat_session_cookie_name)
        if cookie_token:
            token = cookie_token

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="En-tête d'autorisation manquant (Bearer token ou session cookie requis)",
        )

    payload = decode_supabase_jwt(token)
    user_id = payload.get("sub") or payload.get("id")

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiant utilisateur introuvable dans le jeton",
        )

    # Vérification d'état, de blocage/suspension et de rôle avec cache mémoire 30s
    from app.database.connection import db_manager
    from datetime import datetime, timezone
    import time
    import json

    db_role = payload.get("role", "authenticated")
    db_tier = "free"

    global _user_profile_cache, _maintenance_cache
    if "_user_profile_cache" not in globals():
        _user_profile_cache = {}
    if "_maintenance_cache" not in globals():
        _maintenance_cache = {"enabled": False, "message": "", "time": 0}

    now = time.time()
    now_utc = datetime.now(timezone.utc)

    # 1. Vérification du mode maintenance (cache 15s)
    if now - _maintenance_cache["time"] > 15:
        try:
            with db_manager.connect() as conn:
                m_rows = conn.run("SELECT value FROM public.system_settings WHERE key = 'maintenance_mode'")
                if m_rows and m_rows[0][0]:
                    val = m_rows[0][0]
                    if isinstance(val, str):
                        val = json.loads(val)
                    _maintenance_cache["enabled"] = bool(val.get("enabled", False))
                    _maintenance_cache["message"] = str(val.get("message", "SD CHAT AI est actuellement en maintenance."))
                    _maintenance_cache["time"] = now
        except Exception as m_err:
            logger.debug("Vérification maintenance_mode: %s", m_err)

    cached = _user_profile_cache.get(str(user_id))
    if cached and (now - cached["time"] < 30):
        db_role = cached["role"]
        db_tier = cached["tier"]
        acc_status = cached.get("status", "active")
        if acc_status == "blocked":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Votre compte a été bloqué définitivement. Raison: {cached.get('reason') or 'Non spécifiée'}"
            )
        if acc_status == "suspended" or cached.get("is_suspended"):
            susp_until = cached.get("suspended_until")
            if susp_until and susp_until > now_utc:
                exp_str = susp_until.strftime("%d/%m/%Y à %H:%M UTC")
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Votre compte est temporairement suspendu jusqu'au {exp_str}. Raison: {cached.get('reason') or 'Non spécifiée'}"
                )
            elif not susp_until:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Votre compte a été suspendu par un administrateur. Raison: {cached.get('reason') or 'Non spécifiée'}"
                )
    else:
        try:
            with db_manager.connect() as conn:
                rows = conn.run(
                    """
                    SELECT role, is_suspended, tier, status, suspended_until, suspension_reason, last_active_at
                    FROM public.profiles 
                    WHERE id = :uid
                    """,
                    uid=str(user_id)
                )
                if rows:
                    row_role, is_suspended, row_tier, r_status, r_susp_until, r_reason, r_last_active = rows[0]
                    r_status = r_status or ("suspended" if is_suspended else "active")
                    
                    # Vérifier si compte bloqué
                    if r_status == "blocked":
                        _user_profile_cache[str(user_id)] = {
                            "role": row_role or "user",
                            "is_suspended": True,
                            "status": "blocked",
                            "reason": r_reason,
                            "tier": row_tier or "free",
                            "time": now,
                        }
                        raise HTTPException(
                            status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"Votre compte a été bloqué définitivement. Raison: {r_reason or 'Non spécifiée'}"
                        )
                    
                    # Vérifier si compte suspendu
                    if r_status == "suspended" or is_suspended is True:
                        if r_susp_until and r_susp_until > now_utc:
                            _user_profile_cache[str(user_id)] = {
                                "role": row_role or "user",
                                "is_suspended": True,
                                "status": "suspended",
                                "suspended_until": r_susp_until,
                                "reason": r_reason,
                                "tier": row_tier or "free",
                                "time": now,
                            }
                            exp_str = r_susp_until.strftime("%d/%m/%Y à %H:%M UTC")
                            raise HTTPException(
                                status_code=status.HTTP_403_FORBIDDEN,
                                detail=f"Votre compte est temporairement suspendu jusqu'au {exp_str}. Raison: {r_reason or 'Non spécifiée'}"
                            )
                        elif r_susp_until and r_susp_until <= now_utc:
                            # Levée automatique de la suspension expirée
                            conn.run(
                                """
                                UPDATE public.profiles 
                                SET status = 'active', is_suspended = false, suspended_until = NULL, suspension_reason = NULL, updated_at = NOW() 
                                WHERE id = :uid
                                """,
                                uid=str(user_id)
                            )
                            r_status = "active"
                            is_suspended = False
                        else:
                            _user_profile_cache[str(user_id)] = {
                                "role": row_role or "user",
                                "is_suspended": True,
                                "status": "suspended",
                                "reason": r_reason,
                                "tier": row_tier or "free",
                                "time": now,
                            }
                            raise HTTPException(
                                status_code=status.HTTP_403_FORBIDDEN,
                                detail=f"Votre compte a été suspendu par un administrateur. Raison: {r_reason or 'Non spécifiée'}"
                            )

                    if row_role:
                        db_role = row_role
                    if row_tier:
                        db_tier = row_tier

                    # Mettre à jour last_active_at si > 60s
                    last_active_ts = r_last_active.timestamp() if r_last_active else 0
                    if now - last_active_ts > 60:
                        try:
                            conn.run("UPDATE public.profiles SET last_active_at = NOW() WHERE id = :uid", uid=str(user_id))
                        except Exception:
                            pass

                    _user_profile_cache[str(user_id)] = {
                        "role": db_role,
                        "is_suspended": False,
                        "status": "active",
                        "tier": db_tier,
                        "time": now,
                    }
        except HTTPException:
            raise
        except Exception as e:
            logger.warning("Erreur vérification profil pour %s: %s", user_id, e)

    # Bloquer les non-admins si maintenance active
    ADMIN_ROLES = {"owner", "admin", "support", "analyst"}
    if _maintenance_cache.get("enabled") and db_role not in ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_maintenance_cache.get("message") or "SD CHAT AI est temporairement en maintenance."
        )

    return AuthenticatedUser(
        id=str(user_id),
        email=payload.get("email"),
        role=db_role,
        tier=db_tier,
        full_name=payload.get("user_metadata", {}).get("full_name"),
        avatar_url=payload.get("user_metadata", {}).get("avatar_url"),
    )


async def get_current_user_optional(
    request: Request = None,
    authorization: Optional[str] = Header(None),
) -> Optional[AuthenticatedUser]:
    """Extrait l'utilisateur authentifié s'il est présent, sans lever 401 si absent."""
    if not authorization and (request is None or not request.cookies.get(settings.sd_chat_session_cookie_name)):
        return None
    try:
        return await get_current_user(request=request, authorization=authorization)
    except HTTPException:
        return None


ADMIN_STAFF_ROLES = {"owner", "admin", "support", "analyst"}


async def get_current_admin_user(
    request: Request = None,
    authorization: Optional[str] = Header(None),
) -> AuthenticatedUser:
    """
    Dépendance stricte de sécurité réservée à l'équipe administrative (owner, admin, support, analyst).
    Exige un utilisateur connecté ET dont le rôle administratif est validé côté serveur dans Supabase.
    """
    user = await get_current_user(request=request, authorization=authorization)

    # Double vérification stricte en base de données
    from app.database.connection import db_manager
    with db_manager.connect() as conn:
        rows = conn.run(
            """
            SELECT p.role, p.is_suspended, c.is_super_admin
            FROM public.profiles p
            LEFT JOIN public.admin_credentials c ON c.id = p.id
            WHERE p.id = :uid
            """,
            uid=user.id
        )
        if not rows:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès interdit. Profil administrateur introuvable."
            )
        role, is_suspended, is_super = rows[0]
        if is_suspended:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès interdit. Compte administrateur suspendu."
            )

        # Élévation automatique pour le Super Admin / Créateur SD officiel
        effective_role = role
        if is_super and role in ("admin", "owner", None):
            effective_role = "owner"
        elif not role or role not in ADMIN_STAFF_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Accès interdit. Privilèges administrateur requis."
            )

    user.role = effective_role
    return user


def require_role(*allowed_roles: str):
    """
    Fabrique de dépendance FastAPI vérifiant que l'utilisateur administratif connecté
    possède l'un des rôles autorisés (vérification stricte côté serveur).
    """
    async def _role_checker(
        current_admin: AuthenticatedUser = Depends(get_current_admin_user),
    ) -> AuthenticatedUser:
        if current_admin.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Action non autorisée. Privilèges insuffisants pour le rôle '{current_admin.role}'. Rôle requis : {', '.join(allowed_roles)}.",
            )
        return current_admin

    return _role_checker


def create_admin_access_token(user_id: str, email: str, role: str = "admin", expires_delta_hours: int = 24) -> str:
    """Génère un jeton JWT d'administration sécurisé signé côté backend."""
    from datetime import datetime, timezone, timedelta
    expire = datetime.now(timezone.utc) + timedelta(hours=expires_delta_hours)
    to_encode = {
        "sub": user_id,
        "email": email,
        "role": role,
        "exp": int(expire.timestamp()),
        "iat": int(datetime.now(timezone.utc).timestamp()),
        "iss": "sd-chat-ai-admin",
    }
    secret = settings.supabase_jwt_secret
    if not secret:
        raise RuntimeError("SUPABASE_JWT_SECRET manquant côté serveur.")
    return jwt.encode(to_encode, secret, algorithm="HS256")


def create_user_access_token(user_id: str, email: str, role: str = "user", expires_delta_days: int = 30) -> str:
    """Génère un jeton JWT de session utilisateur sécurisé signé côté backend (compatible get_current_user)."""
    from datetime import datetime, timezone, timedelta
    expire = datetime.now(timezone.utc) + timedelta(days=expires_delta_days)
    to_encode = {
        "sub": user_id,
        "email": email,
        "role": role,
        "exp": int(expire.timestamp()),
        "iat": int(datetime.now(timezone.utc).timestamp()),
        "iss": "sd-chat-ai-backend",
        "aud": "authenticated",
    }
    secret = settings.supabase_jwt_secret
    if not secret:
        raise RuntimeError("SUPABASE_JWT_SECRET manquant côté serveur.")
    return jwt.encode(to_encode, secret, algorithm="HS256")


def _get_csrf_signing_key() -> bytes:
    secret = settings.supabase_jwt_secret
    if not secret:
        raise RuntimeError("SUPABASE_JWT_SECRET manquant côté serveur.")
    return f"csrf:{secret}".encode("utf-8")


def generate_csrf_token(session_token: str) -> str:
    """Génère un jeton CSRF aléatoire lié cryptographiquement au sub et à l'instance de session."""
    payload = decode_supabase_jwt(session_token)
    sub = str(payload.get("sub") or payload.get("id") or "").strip()
    exp = payload.get("exp")
    if not sub or exp is None:
        raise RuntimeError("Impossible de lier le jeton CSRF : sub ou exp manquant.")
    session_fp = hashlib.sha256(session_token.encode("utf-8")).hexdigest()[:16]
    nonce = secrets.token_urlsafe(24)
    msg = f"{sub}:{session_fp}:{int(exp)}:{nonce}".encode("utf-8")
    sig = hmac.new(_get_csrf_signing_key(), msg, hashlib.sha256).hexdigest()
    return f"{nonce}.{sig}"


def verify_csrf_token(
    session_token: Optional[str],
    csrf_cookie: Optional[str],
    csrf_header: Optional[str],
) -> bool:
    """Vérifie en temps constant que le jeton CSRF correspond au cookie, au sub et à la session active."""
    if not session_token or not csrf_cookie or not csrf_header or "." not in csrf_header:
        return False
    if not hmac.compare_digest(csrf_cookie, csrf_header):
        return False
    try:
        payload = decode_supabase_jwt(session_token)
    except HTTPException:
        return False
    sub = str(payload.get("sub") or payload.get("id") or "").strip()
    exp = payload.get("exp")
    if not sub or exp is None or float(exp) <= time.time():
        return False
    session_fp = hashlib.sha256(session_token.encode("utf-8")).hexdigest()[:16]
    nonce, sig = csrf_header.rsplit(".", 1)
    if not nonce or not sig:
        return False
    msg = f"{sub}:{session_fp}:{int(exp)}:{nonce}".encode("utf-8")
    expected_sig = hmac.new(_get_csrf_signing_key(), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected_sig)


_CSRF_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_CSRF_EXEMPT_PATHS = {
    "/api/v1/billing/webhook",
    "/v1/billing/webhook",
    "/api/v1/auth/login",
    "/v1/auth/login",
    "/api/v1/auth/signup",
    "/v1/auth/signup",
    "/api/v1/auth/sd-id/callback",
    "/v1/auth/sd-id/callback",
    "/api/v1/admin/auth/login",
    "/v1/admin/auth/login",
    "/api/v1/admin/auth/register",
    "/v1/admin/auth/register",
    "/api/admin/auth/login",
    "/admin/auth/login",
    "/api/admin/auth/register",
    "/admin/auth/register",
}


def _get_allowed_csrf_origins() -> set[str]:
    origins = {o.strip().rstrip("/") for o in settings.cors_origins if o and o.strip() != "*"}
    for uri in settings.sd_id_allowed_redirect_uris:
        parsed = urlparse((uri or "").strip())
        if parsed.scheme in ("http", "https") and parsed.netloc:
            origins.add(f"{parsed.scheme}://{parsed.netloc}")
    return origins


def _extract_request_origin(request: Request) -> str:
    origin_hdr = request.headers.get("origin")
    if origin_hdr:
        return origin_hdr.strip().rstrip("/")
    referer_hdr = request.headers.get("referer")
    if referer_hdr:
        parsed = urlparse(referer_hdr.strip())
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
    return ""


class CSRFProtectionMiddleware(BaseHTTPMiddleware):
    """Protection CSRF pour les requêtes mutantes authentifiées par cookie sd_chat_session."""

    async def dispatch(self, request: Request, call_next):
        if request.method.upper() not in _CSRF_MUTATING_METHODS:
            return await call_next(request)

        if request.url.path in _CSRF_EXEMPT_PATHS:
            return await call_next(request)

        auth_header = request.headers.get("authorization")
        if auth_header:
            parts = auth_header.split()
            if len(parts) != 2 or parts[0].lower() != "bearer":
                return JSONResponse(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    content={"detail": "Format du jeton invalide (doit être 'Bearer <token>')"},
                )
            try:
                decode_supabase_jwt(parts[1])
            except HTTPException as exc:
                return JSONResponse(
                    status_code=exc.status_code,
                    content={"detail": exc.detail},
                )
            return await call_next(request)

        session_cookie = request.cookies.get(settings.sd_chat_session_cookie_name)
        if not session_cookie:
            return await call_next(request)

        request_origin = _extract_request_origin(request)
        if not request_origin or request_origin not in _get_allowed_csrf_origins():
            logger.warning("Requête CSRF bloquée : origine non autorisée sur %s", request.url.path)
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Origine CSRF non autorisée."},
            )

        csrf_cookie = request.cookies.get(settings.sd_chat_csrf_cookie_name)
        csrf_header = request.headers.get("x-csrf-token")
        if not verify_csrf_token(session_cookie, csrf_cookie, csrf_header):
            logger.warning("Requête CSRF bloquée : jeton CSRF invalide ou manquant sur %s", request.url.path)
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Jeton CSRF manquant ou invalide."},
            )

        return await call_next(request)



