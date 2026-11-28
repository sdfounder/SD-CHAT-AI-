import asyncio
import base64
import json
import logging
from typing import Callable, Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, WebSocketException, status
from pydantic import ValidationError

from app.ai.voice.auth import authenticate_websocket
from app.ai.voice.base_provider import BaseVoiceProvider
from app.ai.voice.config import voice_settings
from app.ai.voice.errors import VoiceError
from app.ai.voice.gemini_live_provider import GeminiLiveProvider
from app.ai.voice.models import (
    VoiceClientMessage,
    VoiceClientMessageType,
    VoiceProviderConfig,
    VoiceServerMessage,
    VoiceServerMessageType,
    VoiceSessionInfo,
    VoiceSessionState,
)
from app.ai.voice.quota_guard import VoiceQuotaGuard
from app.ai.voice.session_manager import voice_session_manager
from app.core.rate_limiter import rate_limiter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/voice", tags=["Live Voice"])

_voice_quota_guard = VoiceQuotaGuard(
    settings=voice_settings,
    session_manager=voice_session_manager,
)


def default_voice_provider_factory() -> BaseVoiceProvider:
    """Factory par défaut retournant GeminiLiveProvider (surchargeable en tests)."""
    return GeminiLiveProvider(voice_cfg=voice_settings)


_provider_factory: Callable[[], BaseVoiceProvider] = default_voice_provider_factory


def set_voice_provider_factory(
    factory: Optional[Callable[[], BaseVoiceProvider]],
) -> None:
    global _provider_factory
    _provider_factory = factory or default_voice_provider_factory


async def _send_server_message(websocket: WebSocket, msg: VoiceServerMessage) -> None:
    await websocket.send_text(msg.model_dump_json())


async def _forward_provider_events(
    websocket: WebSocket,
    session: VoiceSessionInfo,
    provider: BaseVoiceProvider,
) -> None:
    """Relaye les événements normalisés du BaseVoiceProvider vers le client WebSocket SD."""
    try:
        async for ev in provider.receive_events():
            if ev.event_type == "status":
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.STATUS,
                        session_id=session.session_id,
                        payload=ev.metadata,
                    ),
                )
            elif ev.event_type == "audio" and ev.audio_bytes:
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.SPEAKING,
                        session_id=session.session_id,
                        payload={"state": VoiceSessionState.SPEAKING.value},
                    ),
                )
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.AUDIO_CHUNK,
                        session_id=session.session_id,
                        payload={
                            "mime_type": ev.metadata.get(
                                "mime_type",
                                f"audio/pcm;rate={voice_settings.output_sample_rate_hz}",
                            ),
                            "data": base64.b64encode(ev.audio_bytes).decode("ascii"),
                        },
                    ),
                )
            elif ev.event_type == "transcript_user" and ev.text:
                msg_type = (
                    VoiceServerMessageType.TRANSCRIPT_FINAL
                    if ev.is_final
                    else VoiceServerMessageType.TRANSCRIPT_PARTIAL
                )
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=msg_type,
                        session_id=session.session_id,
                        payload={"role": "user", "text": ev.text, "is_final": ev.is_final},
                    ),
                )
            elif ev.event_type == "transcript_assistant" and ev.text:
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.ASSISTANT_TRANSCRIPT,
                        session_id=session.session_id,
                        payload={
                            "role": "assistant",
                            "text": ev.text,
                            "is_final": ev.is_final,
                        },
                    ),
                )
            elif ev.event_type == "interrupted":
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.INTERRUPTED,
                        session_id=session.session_id,
                        payload=ev.metadata,
                    ),
                )
            elif ev.event_type == "turn_complete":
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.LISTENING,
                        session_id=session.session_id,
                        payload={"state": VoiceSessionState.LISTENING.value},
                    ),
                )
            elif ev.event_type == "error":
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.ERROR,
                        session_id=session.session_id,
                        payload={
                            "code": ev.metadata.get("code", "VOICE_PROVIDER_ERROR"),
                            "message": ev.text or "Erreur fournisseur vocal.",
                        },
                    ),
                )
    except asyncio.CancelledError:
        pass
    except Exception as exc:
        logger.warning("Arrêt relais provider pour %s: %s", session.session_id, type(exc).__name__)


@router.websocket("/live")
async def voice_live_websocket(websocket: WebSocket):
    """
    Proxy WebSocket bidirectionnel Live Voice (/api/v1/voice/live) :
    Client Flutter <-> FastAPI (Auth, Quota, Session) <-> BaseVoiceProvider (GeminiLiveProvider).
    """
    client_ip = websocket.client.host if websocket.client else "unknown"
    allowed, _retry_after = rate_limiter.is_allowed(f"ws:{client_ip}", "/api/v1/voice/live")
    if not allowed:
        raise WebSocketException(
            code=status.WS_1008_POLICY_VIOLATION,
            reason="Trop de tentatives de connexion vocale.",
        )

    # 1. Authentification stricte AVANT acceptation
    try:
        user = await authenticate_websocket(websocket)
    except VoiceError as auth_err:
        logger.warning("Handshake WebSocket vocal refusé (%s)", auth_err.code)
        raise WebSocketException(
            code=auth_err.ws_close_code,
            reason=auth_err.message[:120],
        ) from auth_err

    # 2. Contrôle quota & session unique AVANT acceptation
    session: Optional[VoiceSessionInfo] = None
    try:
        quota_snapshot = await _voice_quota_guard.authorize_session_open(
            user.id,
            plan_override=user.tier,
        )
        session = await voice_session_manager.create_session(
            user_id=user.id,
            plan=quota_snapshot.plan,
            max_duration_seconds=quota_snapshot.max_session_seconds,
        )
    except VoiceError as err:
        logger.info("Ouverture session vocale refusée pour %s: %s", user.id, err.code)
        raise WebSocketException(
            code=err.ws_close_code,
            reason=err.message[:120],
        ) from err

    # 3. Connexion au provider avant démarrage du flux
    provider = _provider_factory()
    provider_cfg = VoiceProviderConfig(
        session_id=session.session_id,
        user_id=user.id,
        language=session.language,
        sample_rate_hz=voice_settings.sample_rate_hz,
        channels=voice_settings.channels,
        system_instruction=(
            "Tu es SD CHAT AI, l'assistant vocal officiel de l'écosystème SD créé par Sekou Diaby. "
            "Réponds de façon claire, naturelle, concise et précise en français sauf demande contraire."
        ),
    )

    await websocket.accept()
    end_reason = "normal_close"
    forward_task: Optional[asyncio.Task[None]] = None

    try:
        try:
            await provider.initialize(provider_cfg)
        except VoiceError as prov_err:
            end_reason = "provider_unavailable"
            await _send_server_message(
                websocket,
                VoiceServerMessage(
                    type=VoiceServerMessageType.ERROR,
                    session_id=session.session_id,
                    payload={"code": prov_err.code, "message": prov_err.message},
                ),
            )
            await _send_server_message(
                websocket,
                VoiceServerMessage(
                    type=VoiceServerMessageType.SESSION_END,
                    session_id=session.session_id,
                    payload={"reason": end_reason},
                ),
            )
            return

        await _send_server_message(
            websocket,
            VoiceServerMessage(
                type=VoiceServerMessageType.SESSION_READY,
                session_id=session.session_id,
                payload={
                    "state": VoiceSessionState.READY.value,
                    "provider": provider.provider_name,
                    "input_sample_rate_hz": voice_settings.sample_rate_hz,
                    "output_sample_rate_hz": voice_settings.output_sample_rate_hz,
                },
            ),
        )
        await _send_server_message(
            websocket,
            VoiceServerMessage(
                type=VoiceServerMessageType.QUOTA,
                session_id=session.session_id,
                payload=quota_snapshot.model_dump(),
            ),
        )

        forward_task = asyncio.create_task(
            _forward_provider_events(websocket, session, provider)
        )

        loop = asyncio.get_running_loop()
        started_monotonic = loop.time()

        while True:
            elapsed = loop.time() - started_monotonic
            remaining_session = session.max_duration_seconds - elapsed
            if remaining_session <= 0:
                end_reason = "max_duration_reached"
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.SESSION_END,
                        session_id=session.session_id,
                        payload={"reason": end_reason},
                    ),
                )
                break

            wait_timeout = min(
                float(voice_settings.inactivity_timeout_seconds),
                max(0.1, remaining_session),
            )
            try:
                raw_message = await asyncio.wait_for(websocket.receive(), timeout=wait_timeout)
            except asyncio.TimeoutError:
                end_reason = (
                    "max_duration_reached"
                    if (loop.time() - started_monotonic) >= session.max_duration_seconds
                    else "inactivity_timeout"
                )
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.SESSION_END,
                        session_id=session.session_id,
                        payload={"reason": end_reason},
                    ),
                )
                break

            if raw_message.get("type") == "websocket.disconnect":
                end_reason = "client_disconnected"
                break

            # Support frame binaire PCM brut
            raw_bytes = raw_message.get("bytes")
            if raw_bytes is not None:
                if len(raw_bytes) > voice_settings.max_audio_chunk_bytes:
                    await _send_server_message(
                        websocket,
                        VoiceServerMessage(
                            type=VoiceServerMessageType.ERROR,
                            session_id=session.session_id,
                            payload={
                                "code": "VOICE_PROTOCOL_ERROR",
                                "message": "Chunk audio trop volumineux.",
                            },
                        ),
                    )
                    continue
                await voice_session_manager.touch_session(
                    session.session_id,
                    state=VoiceSessionState.LISTENING,
                )
                if not session.is_muted:
                    await provider.send_audio(raw_bytes)
                continue

            text_data = raw_message.get("text")
            if text_data is None:
                continue

            if len(text_data.encode("utf-8")) > voice_settings.max_control_message_bytes * 6:
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.ERROR,
                        session_id=session.session_id,
                        payload={
                            "code": "VOICE_PROTOCOL_ERROR",
                            "message": "Payload WebSocket trop volumineux.",
                        },
                    ),
                )
                continue

            try:
                parsed_json = json.loads(text_data)
                client_msg = VoiceClientMessage.model_validate(parsed_json)
            except (json.JSONDecodeError, ValidationError):
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.ERROR,
                        session_id=session.session_id,
                        payload={
                            "code": "VOICE_PROTOCOL_ERROR",
                            "message": "Format de message vocal invalide.",
                        },
                    ),
                )
                continue

            if client_msg.type == VoiceClientMessageType.PING:
                await voice_session_manager.touch_session(session.session_id)
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.PONG,
                        session_id=session.session_id,
                    ),
                )
            elif client_msg.type in (
                VoiceClientMessageType.MUTE,
                VoiceClientMessageType.UNMUTE,
            ):
                muted = (
                    True
                    if client_msg.type == VoiceClientMessageType.MUTE
                    and client_msg.payload.get("muted", True)
                    else (
                        False
                        if client_msg.type == VoiceClientMessageType.UNMUTE
                        else bool(client_msg.payload.get("muted", True))
                    )
                )
                await voice_session_manager.touch_session(session.session_id, is_muted=muted)
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.STATUS,
                        session_id=session.session_id,
                        payload={"state": session.state.value, "is_muted": muted},
                    ),
                )
            elif client_msg.type in (
                VoiceClientMessageType.CONFIG,
                VoiceClientMessageType.START,
            ):
                lang = client_msg.payload.get("language")
                conv_id = client_msg.payload.get("conversation_id")
                await voice_session_manager.touch_session(
                    session.session_id,
                    language=str(lang) if isinstance(lang, str) and lang.strip() else None,
                    conversation_id=str(conv_id) if isinstance(conv_id, str) and conv_id.strip() else None,
                )
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.STATUS,
                        session_id=session.session_id,
                        payload={
                            "state": session.state.value,
                            "language": session.language,
                            "configured": True,
                        },
                    ),
                )
            elif client_msg.type in (
                VoiceClientMessageType.AUDIO,
                VoiceClientMessageType.AUDIO_CHUNK,
            ):
                b64_data = client_msg.payload.get("data")
                if not isinstance(b64_data, str) or not b64_data:
                    await _send_server_message(
                        websocket,
                        VoiceServerMessage(
                            type=VoiceServerMessageType.ERROR,
                            session_id=session.session_id,
                            payload={
                                "code": "VOICE_PROTOCOL_ERROR",
                                "message": "Champ audio 'data' manquant.",
                            },
                        ),
                    )
                    continue
                try:
                    pcm_bytes = base64.b64decode(b64_data, validate=True)
                except Exception:
                    await _send_server_message(
                        websocket,
                        VoiceServerMessage(
                            type=VoiceServerMessageType.ERROR,
                            session_id=session.session_id,
                            payload={
                                "code": "VOICE_PROTOCOL_ERROR",
                                "message": "Encodage base64 audio invalide.",
                            },
                        ),
                    )
                    continue
                if len(pcm_bytes) > voice_settings.max_audio_chunk_bytes:
                    await _send_server_message(
                        websocket,
                        VoiceServerMessage(
                            type=VoiceServerMessageType.ERROR,
                            session_id=session.session_id,
                            payload={
                                "code": "VOICE_PROTOCOL_ERROR",
                                "message": "Chunk audio supérieur à la limite autorisée.",
                            },
                        ),
                    )
                    continue
                await voice_session_manager.touch_session(
                    session.session_id,
                    state=VoiceSessionState.LISTENING,
                )
                if not session.is_muted:
                    await provider.send_audio(pcm_bytes)
            elif client_msg.type == VoiceClientMessageType.INTERRUPT:
                await voice_session_manager.touch_session(
                    session.session_id,
                    state=VoiceSessionState.LISTENING,
                )
                await provider.interrupt()
            elif client_msg.type == VoiceClientMessageType.END_SESSION:
                end_reason = "client_end_session"
                await _send_server_message(
                    websocket,
                    VoiceServerMessage(
                        type=VoiceServerMessageType.SESSION_END,
                        session_id=session.session_id,
                        payload={"reason": end_reason},
                    ),
                )
                break

    except WebSocketDisconnect:
        end_reason = "client_disconnected"
    except Exception as exc:
        end_reason = "internal_error"
        logger.exception("Erreur proxy Live Voice %s: %s", session.session_id, type(exc).__name__)
    finally:
        if forward_task is not None and not forward_task.done():
            forward_task.cancel()
            try:
                await forward_task
            except asyncio.CancelledError:
                pass
        await provider.close()
        await voice_session_manager.end_session(user.id, session.session_id, reason=end_reason)
        try:
            await websocket.close()
        except Exception:
            pass
