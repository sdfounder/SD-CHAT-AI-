import asyncio
import time
import jwt
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.core.security import AuthenticatedUser
from app.ai.voice.base_provider import BaseVoiceProvider
from app.ai.voice.config import VoiceSettings
from app.ai.voice.errors import (
    VoiceQuotaExceededError,
    VoiceSessionConflictError,
)
from app.ai.voice.models import VoiceSessionState
from app.ai.voice.quota_guard import InMemoryVoiceUsageStore, VoiceQuotaGuard
from app.ai.voice.session_manager import VoiceSessionManager, voice_session_manager
from app.core.rate_limiter import rate_limiter

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_voice_state():
    """Réinitialise l'état mémoire vocal et le rate-limiter entre chaque test."""
    rate_limiter._access_records.clear()
    asyncio.run(voice_session_manager.cleanup_expired_sessions())
    voice_session_manager._active_by_user.clear()
    voice_session_manager._sessions_by_id.clear()
    yield
    asyncio.run(voice_session_manager.cleanup_expired_sessions())
    voice_session_manager._active_by_user.clear()
    voice_session_manager._sessions_by_id.clear()


def _make_hs256_jwt(payload: dict, secret: str = "super-secret-jwt-token-sd-dev-2026") -> str:
    return jwt.encode(payload, secret, algorithm="HS256")


# ====================================================================
# 1. CONTRAT ABSTRAIT BaseVoiceProvider
# ====================================================================

def test_base_voice_provider_is_abstract():
    with pytest.raises(TypeError):
        BaseVoiceProvider()  # type: ignore[abstract]

    required = {
        "provider_name",
        "initialize",
        "send_audio",
        "send_control",
        "receive_events",
        "interrupt",
        "close",
    }
    assert required.issubset(BaseVoiceProvider.__abstractmethods__)


# ====================================================================
# 2. GESTION DES SESSIONS (VoiceSessionManager)
# ====================================================================

def test_session_manager_lifecycle_conflict_and_lock_release():
    mgr = VoiceSessionManager(VoiceSettings(inactivity_timeout_seconds=10, max_session_duration_seconds=60))

    async def _run():
        s1 = await mgr.create_session(user_id="u-sess-1", plan="free")
        assert s1.state == VoiceSessionState.READY
        assert await mgr.has_active_session("u-sess-1") is True

        # Session concurrente refusée
        with pytest.raises(VoiceSessionConflictError):
            await mgr.create_session(user_id="u-sess-1", plan="free")

        # Fin de session -> libération du verrou et état ENDED garanti
        ended = await mgr.end_session("u-sess-1", s1.session_id, reason="done")
        assert ended is not None
        assert ended.state == VoiceSessionState.ENDED
        assert await mgr.has_active_session("u-sess-1") is False

        # Nouvelle session possible après fermeture
        s2 = await mgr.create_session(user_id="u-sess-1", plan="free")
        assert s2.session_id != s1.session_id
        assert s2.state == VoiceSessionState.READY

    asyncio.run(_run())


def test_session_manager_timeout_cleanup():
    mgr = VoiceSessionManager(VoiceSettings(inactivity_timeout_seconds=5, max_session_duration_seconds=30))

    async def _run():
        s = await mgr.create_session(user_id="u-timeout", plan="free")
        # Simuler une inactivité dépassant 5s
        s.last_activity_at = s.last_activity_at.replace(year=2020)
        cleaned = await mgr.cleanup_expired_sessions()
        assert s.session_id in cleaned
        assert s.state == VoiceSessionState.ENDED
        assert s.end_reason == "inactivity_timeout"
        assert await mgr.has_active_session("u-timeout") is False

    asyncio.run(_run())


# ====================================================================
# 3. QUOTAS VOCAUX (VoiceQuotaGuard)
# ====================================================================

def test_voice_quota_guard_plans_limits_and_no_fake_consumption():
    mgr = VoiceSessionManager()
    store = InMemoryVoiceUsageStore()
    guard = VoiceQuotaGuard(usage_store=store, session_manager=mgr)

    async def _run():
        snap_free = await guard.authorize_session_open("u-q1", plan_override="free")
        assert snap_free.plan == "free"
        assert snap_free.daily_limit_seconds == 120
        assert snap_free.used_seconds == 0
        assert snap_free.remaining_seconds == 120
        assert snap_free.is_persistent is False

        snap_vip = await guard.authorize_session_open("u-q2", plan_override="vip")
        assert snap_vip.plan == "vip"
        assert snap_vip.daily_limit_seconds == 2700
        assert snap_vip.max_session_seconds == 600

        # Epuisement simulé dans le store de test -> refus strict
        store.add_used_seconds("u-q1", 120)
        with pytest.raises(VoiceQuotaExceededError):
            await guard.authorize_session_open("u-q1", plan_override="free")

        # Session concurrente refusée par le guard
        await mgr.create_session(user_id="u-q2", plan="vip")
        with pytest.raises(VoiceSessionConflictError):
            await guard.authorize_session_open("u-q2", plan_override="vip")

    asyncio.run(_run())


# ====================================================================
# 4. AUTHENTIFICATION & WEBSOCKET /api/v1/voice/live
# ====================================================================

def test_websocket_rejects_missing_invalid_expired_and_missing_sub_before_session(monkeypatch):
    # Aucun token
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/api/v1/voice/live"):
            pass

    # Token invalide
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/api/v1/voice/live",
            headers={"Authorization": "Bearer invalid.jwt.token"},
        ):
            pass

    # Token expiré
    expired_token = _make_hs256_jwt({"sub": "u-exp", "exp": int(time.time()) - 60})
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/api/v1/voice/live",
            headers={"Authorization": f"Bearer {expired_token}"},
        ):
            pass
    assert asyncio.run(voice_session_manager.has_active_session("u-exp")) is False

    # Token sans claim sub/id
    no_sub_token = _make_hs256_jwt({"email": "nosub@sd-chat.ai", "exp": int(time.time()) + 300})
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/api/v1/voice/live",
            headers={"Authorization": f"Bearer {no_sub_token}"},
        ):
            pass


def test_websocket_authorized_control_protocol_errors_and_cleanup(monkeypatch):
    from app.api.v1.endpoints.voice import set_voice_provider_factory

    class _StubProvider(BaseVoiceProvider):
        @property
        def provider_name(self) -> str:
            return "stub"

        async def initialize(self, config):
            return None

        async def send_audio(self, audio_bytes: bytes) -> None:
            return None

        async def send_control(self, event_type: str, payload=None) -> None:
            return None

        async def receive_events(self):
            if False:
                yield None

        async def interrupt(self) -> None:
            return None

        async def close(self) -> None:
            return None

    async def _fake_auth(websocket):
        return AuthenticatedUser(
            id="u-ws-valid",
            email="ws@sd-chat.ai",
            role="user",
            tier="premium",
        )

    monkeypatch.setattr("app.api.v1.endpoints.voice.authenticate_websocket", _fake_auth)
    set_voice_provider_factory(lambda: _StubProvider())

    try:
        with client.websocket_connect(
            "/api/v1/voice/live",
            headers={"Authorization": "Bearer valid-test-token"},
        ) as ws:
            # 1. Messages initiaux session_ready + quota
            msg_status = ws.receive_json()
            assert msg_status["type"] == "session_ready"
            assert msg_status["payload"]["state"] == "ready"
            session_id = msg_status["session_id"]

            msg_quota = ws.receive_json()
            assert msg_quota["type"] == "quota"
            assert msg_quota["payload"]["plan"] == "premium"
            assert msg_quota["payload"]["is_persistent"] is False

            # 2. Session concurrente refusée pendant que le socket est ouvert
            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect(
                    "/api/v1/voice/live",
                    headers={"Authorization": "Bearer valid-test-token"},
                ):
                    pass

            # 3. Ping -> Pong
            ws.send_json({"type": "ping", "payload": {}})
            pong = ws.receive_json()
            assert pong["type"] == "pong"
            assert pong["session_id"] == session_id

            # 4. Mute & Config
            ws.send_json({"type": "mute", "payload": {"muted": True}})
            mute_ack = ws.receive_json()
            assert mute_ack["type"] == "status"
            assert mute_ack["payload"]["is_muted"] is True

            ws.send_json({"type": "config", "payload": {"language": "fr"}})
            cfg_ack = ws.receive_json()
            assert cfg_ack["type"] == "status"
            assert cfg_ack["payload"]["configured"] is True

            # 5. Message malformé -> erreur contrôlée
            ws.send_text("{not-valid-json")
            err_proto = ws.receive_json()
            assert err_proto["type"] == "error"
            assert err_proto["payload"]["code"] == "VOICE_PROTOCOL_ERROR"

            # 6. Audio sans champ data -> erreur contrôlée
            ws.send_json({"type": "audio", "payload": {}})
            err_audio = ws.receive_json()
            assert err_audio["type"] == "error"
            assert err_audio["payload"]["code"] == "VOICE_PROTOCOL_ERROR"

            # 7. Fin de session explicite
            ws.send_json({"type": "end_session", "payload": {}})
            end_msg = ws.receive_json()
            assert end_msg["type"] == "session_end"
            assert end_msg["payload"]["reason"] == "client_end_session"
    finally:
        set_voice_provider_factory(None)

    # Verrou libéré après fermeture
    assert asyncio.run(voice_session_manager.has_active_session("u-ws-valid")) is False
