import asyncio
import base64
import json
from typing import Any, List, Optional
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from app.core.security import AuthenticatedUser
from app.core.rate_limiter import rate_limiter
from app.api.v1.endpoints.voice import set_voice_provider_factory
from app.ai.voice.config import VoiceSettings
from app.ai.voice.errors import VoiceProtocolError, VoiceProviderUnavailableError
from app.ai.voice.gemini_live_provider import GeminiLiveProvider
from app.ai.voice.models import VoiceProviderConfig
from app.ai.voice.session_manager import voice_session_manager

client = TestClient(app)


class _FakeGeminiWebSocket:
    """WebSocket Gemini Live mocké en mémoire (0 appel réseau réel)."""

    def __init__(self, incoming_messages: Optional[List[str]] = None):
        self.sent_messages: List[str] = []
        self.closed = False
        self._queue: asyncio.Queue[Optional[str]] = asyncio.Queue()
        for m in incoming_messages or []:
            self._queue.put_nowait(m)

    async def send(self, data: str) -> None:
        self.sent_messages.append(data)

    async def recv(self) -> Optional[str]:
        return await self._queue.get()

    async def close(self) -> None:
        self.closed = True
        await self._queue.put(None)

    async def push_server_message(self, payload: dict) -> None:
        await self._queue.put(json.dumps(payload))


@pytest.fixture(autouse=True)
def _cleanup():
    rate_limiter._access_records.clear()
    set_voice_provider_factory(None)
    voice_session_manager._active_by_user.clear()
    voice_session_manager._sessions_by_id.clear()
    yield
    set_voice_provider_factory(None)
    voice_session_manager._active_by_user.clear()
    voice_session_manager._sessions_by_id.clear()


# ====================================================================
# 1. TESTS UNITAIRES GeminiLiveProvider (MOCKÉ)
# ====================================================================

def test_gemini_live_provider_missing_key_never_exposes_secret():
    provider = GeminiLiveProvider(api_key="")
    cfg = VoiceProviderConfig(session_id="vs_1", user_id="u1")

    async def _run():
        with pytest.raises(VoiceProviderUnavailableError) as exc_info:
            await provider.initialize(cfg)
        assert "AIza" not in str(exc_info.value)

    asyncio.run(_run())


def test_gemini_live_provider_setup_audio_transcripts_interrupt_and_close():
    fake_ws = _FakeGeminiWebSocket(
        incoming_messages=[json.dumps({"setupComplete": {}})]
    )
    captured_headers = {}

    async def _fake_connect(uri, *, additional_headers=None):
        captured_headers.update(additional_headers or {})
        return fake_ws

    provider = GeminiLiveProvider(
        api_key="test-gemini-key-mock-only",
        ws_connect_fn=_fake_connect,
    )
    cfg = VoiceProviderConfig(
        session_id="vs_2",
        user_id="u2",
        language="fr",
        system_instruction="Sois concis.",
    )

    async def _run():
        await provider.initialize(cfg)
        # Clé transmise uniquement via header HTTP x-goog-api-key
        assert captured_headers.get("x-goog-api-key") == "test-gemini-key-mock-only"
        setup_sent = json.loads(fake_ws.sent_messages[0])
        assert "setup" in setup_sent
        assert setup_sent["setup"]["generationConfig"]["responseModalities"] == ["AUDIO"]

        # Envoi audio PCM 16 kHz
        await provider.send_audio(b"\x01\x02" * 160)
        audio_sent = json.loads(fake_ws.sent_messages[1])
        assert audio_sent["realtimeInput"]["mediaChunks"][0]["mimeType"] == "audio/pcm;rate=16000"

        # Réception audio 24 kHz + transcriptions + interruption provider
        pcm_out = b"\x03\x04" * 240
        await fake_ws.push_server_message(
            {
                "serverContent": {
                    "inputTranscription": {"text": "Bonjour", "finished": True},
                    "outputTranscription": {"text": "Salut !", "finished": True},
                    "modelTurn": {
                        "parts": [
                            {
                                "inlineData": {
                                    "mimeType": "audio/pcm;rate=24000",
                                    "data": base64.b64encode(pcm_out).decode("ascii"),
                                }
                            }
                        ]
                    },
                    "interrupted": True,
                    "turnComplete": True,
                }
            }
        )

        # Laisser la boucle de lecture traiter le message avant fermeture
        await asyncio.sleep(0.05)
        # Interruption client
        await provider.interrupt()
        await provider.close()

        events = []
        async for ev in provider.receive_events():
            events.append(ev)

        types = [e.event_type for e in events]
        assert "status" in types
        assert "transcript_user" in types
        assert "transcript_assistant" in types
        assert "audio" in types
        assert "interrupted" in types
        assert "turn_complete" in types
        assert fake_ws.closed is True

    asyncio.run(_run())


def test_gemini_live_provider_rejects_oversized_audio_and_bounds_queue():
    fake_ws = _FakeGeminiWebSocket(incoming_messages=[json.dumps({"setupComplete": {}})])

    async def _fake_connect(uri, *, additional_headers=None):
        return fake_ws

    small_cfg = VoiceSettings(max_audio_chunk_bytes=1024, outbound_queue_maxsize=8)
    provider = GeminiLiveProvider(
        api_key="test-key",
        voice_cfg=small_cfg,
        ws_connect_fn=_fake_connect,
    )

    async def _run():
        await provider.initialize(VoiceProviderConfig(session_id="vs_q", user_id="u_q"))
        with pytest.raises(VoiceProtocolError):
            await provider.send_audio(b"x" * 2048)

        # Remplir la file bornée sans blocage (backpressure drop oldest)
        for i in range(20):
            await fake_ws.push_server_message(
                {"serverContent": {"outputTranscription": {"text": f"m{i}"}}}
            )
        await asyncio.sleep(0.05)
        assert provider._event_queue.qsize() <= small_cfg.outbound_queue_maxsize
        await provider.close()

    asyncio.run(_run())


# ====================================================================
# 2. TESTS PROXY WEBSOCKET /api/v1/voice/live (MOCKÉ)
# ====================================================================

def test_voice_proxy_full_bidirectional_flow(monkeypatch):
    fake_ws = _FakeGeminiWebSocket(incoming_messages=[json.dumps({"setupComplete": {}})])

    async def _fake_connect(uri, *, additional_headers=None):
        return fake_ws

    async def _fake_auth(websocket):
        return AuthenticatedUser(
            id="u-proxy-1",
            email="proxy@sd-chat.ai",
            role="user",
            tier="vip",
        )

    monkeypatch.setattr("app.api.v1.endpoints.voice.authenticate_websocket", _fake_auth)
    set_voice_provider_factory(
        lambda: GeminiLiveProvider(
            api_key="mock-secret-never-leaked",
            ws_connect_fn=_fake_connect,
        )
    )

    with client.websocket_connect(
        "/api/v1/voice/live",
        headers={"Authorization": "Bearer valid-mock-token"},
    ) as ws:
        # 1. session_ready + quota
        ready = ws.receive_json()
        assert ready["type"] == "session_ready"
        assert ready["payload"]["provider"] == "gemini_live"
        assert ready["payload"]["input_sample_rate_hz"] == 16000
        assert ready["payload"]["output_sample_rate_hz"] == 24000

        quota = ws.receive_json()
        assert quota["type"] == "quota"
        assert quota["payload"]["plan"] == "vip"

        # Consommer l'événement status initial du provider
        prov_status = ws.receive_json()
        assert prov_status["type"] == "status"

        # 2. Envoi audio_chunk validé -> transmis au fake provider
        sample_pcm = base64.b64encode(b"\x10\x20" * 160).decode("ascii")
        ws.send_json({"type": "audio_chunk", "payload": {"data": sample_pcm}})

        # 3. Envoi frame binaire malformée / excessive -> erreur contrôlée
        ws.send_bytes(b"z" * (70 * 1024))
        err_size = ws.receive_json()
        assert err_size["type"] == "error"
        assert err_size["payload"]["code"] == "VOICE_PROTOCOL_ERROR"
        assert "mock-secret-never-leaked" not in json.dumps(err_size)

        # 4. Interruption client -> événement interrupted relayé
        ws.send_json({"type": "interrupt", "payload": {}})
        # Consommer status initial éventuel puis vérifier interrupted
        received_types = []
        for _ in range(3):
            msg = ws.receive_json()
            received_types.append(msg["type"])
            if msg["type"] == "interrupted":
                break
        assert "interrupted" in received_types

        # 5. Fin de session propre
        ws.send_json({"type": "end_session", "payload": {}})
        end_msg = ws.receive_json()
        assert end_msg["type"] == "session_end"
        assert end_msg["payload"]["reason"] == "client_end_session"

    assert fake_ws.closed is True
    assert asyncio.run(voice_session_manager.has_active_session("u-proxy-1")) is False


def test_voice_proxy_provider_unavailable_no_secret_leak(monkeypatch):
    async def _fake_auth(websocket):
        return AuthenticatedUser(
            id="u-proxy-fail",
            email="fail@sd-chat.ai",
            role="user",
            tier="free",
        )

    monkeypatch.setattr("app.api.v1.endpoints.voice.authenticate_websocket", _fake_auth)
    set_voice_provider_factory(lambda: GeminiLiveProvider(api_key=""))

    with client.websocket_connect(
        "/api/v1/voice/live",
        headers={"Authorization": "Bearer valid-mock-token"},
    ) as ws:
        err = ws.receive_json()
        assert err["type"] == "error"
        assert err["payload"]["code"] == "VOICE_PROVIDER_NOT_CONNECTED"
        end = ws.receive_json()
        assert end["type"] == "session_end"
        assert end["payload"]["reason"] == "provider_unavailable"

    assert asyncio.run(voice_session_manager.has_active_session("u-proxy-fail")) is False


def test_voice_proxy_rejects_invalid_token_without_creating_session():
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/api/v1/voice/live",
            headers={"Authorization": "Bearer invalid-token"},
        ):
            pass
