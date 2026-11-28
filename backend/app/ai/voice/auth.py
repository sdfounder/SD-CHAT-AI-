from typing import Mapping
from fastapi import HTTPException, WebSocket, status

from app.ai.voice.errors import VoiceAuthError
from app.core.config import settings
from app.core.security import AuthenticatedUser, get_current_user


class _WebSocketRequestAdapter:
    """Adapte les cookies du handshake WebSocket pour réutiliser get_current_user sans duplication."""

    def __init__(self, cookies: Mapping[str, str]):
        self.cookies = cookies


async def authenticate_websocket(websocket: WebSocket) -> AuthenticatedUser:
    """
    Authentifie le handshake WebSocket avant acceptation :
    - Priorité à l'en-tête Authorization: Bearer <jwt> (Android / client natif).
    - Support contrôlé du cookie HttpOnly sd_chat_session (Web SD ID) si aucun Bearer n'est fourni.
    - Réutilise intégralement decode_supabase_jwt, vérification de suspension/blocage et maintenance.
    - Ne journalise jamais les jetons ni n'accepte d'identifiant client non vérifié.
    """
    auth_header = websocket.headers.get("authorization")
    cookie_token = websocket.cookies.get(settings.sd_chat_session_cookie_name)

    if not auth_header and not cookie_token:
        raise VoiceAuthError(
            "Jeton d'authentification WebSocket manquant.",
            code="VOICE_AUTH_REQUIRED",
            http_status=status.HTTP_401_UNAUTHORIZED,
            ws_close_code=status.WS_1008_POLICY_VIOLATION,
        )

    adapter = _WebSocketRequestAdapter(websocket.cookies)
    try:
        user = await get_current_user(
            authorization=auth_header,
            request=adapter,  # type: ignore[arg-type]
        )
    except HTTPException as exc:
        ws_code = (
            4403
            if exc.status_code == status.HTTP_403_FORBIDDEN
            else status.WS_1008_POLICY_VIOLATION
        )
        err_code = (
            "VOICE_FORBIDDEN"
            if exc.status_code == status.HTTP_403_FORBIDDEN
            else "VOICE_AUTH_INVALID"
        )
        raise VoiceAuthError(
            str(exc.detail or "Authentification WebSocket refusée."),
            code=err_code,
            http_status=exc.status_code,
            ws_close_code=ws_code,
        ) from exc

    if not user.id or not str(user.id).strip():
        raise VoiceAuthError(
            "Identifiant utilisateur invalide dans le jeton.",
            code="VOICE_AUTH_INVALID",
            http_status=status.HTTP_401_UNAUTHORIZED,
            ws_close_code=status.WS_1008_POLICY_VIOLATION,
        )

    return user
