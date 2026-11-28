import asyncio
import base64
import json
import logging
from typing import Any, AsyncIterator, Callable, Dict, Optional
import websockets

from app.ai.voice.base_provider import BaseVoiceProvider
from app.ai.voice.config import VoiceSettings, voice_settings
from app.ai.voice.errors import VoiceProtocolError, VoiceProviderUnavailableError
from app.ai.voice.models import VoiceProviderConfig, VoiceProviderEvent
from app.core.config import settings

logger = logging.getLogger(__name__)


class GeminiLiveProvider(BaseVoiceProvider):
    """
    Fournisseur officiel Google Gemini Live API (BidiGenerateContent WebSocket v1beta).
    - Encapsule entièrement la connexion WebSocket, le setup, le streaming PCM
      16 kHz (input) / 24 kHz (output), les transcriptions et l'interruption (barge-in).
    - Ne journalise ni n'expose jamais GEMINI_API_KEY.
    """

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        voice_cfg: VoiceSettings = voice_settings,
        ws_connect_fn: Optional[Callable[..., Any]] = None,
    ):
        self._api_key = api_key if api_key is not None else settings.gemini_api_key
        self._voice_cfg = voice_cfg
        self._ws_connect_fn = ws_connect_fn or websockets.connect
        self._ws: Any = None
        self._config: Optional[VoiceProviderConfig] = None
        self._closed = False
        self._event_queue: asyncio.Queue[Optional[VoiceProviderEvent]] = asyncio.Queue(
            maxsize=voice_cfg.outbound_queue_maxsize
        )
        self._recv_task: Optional[asyncio.Task[None]] = None

    @property
    def provider_name(self) -> str:
        return "gemini_live"

    def _build_setup_payload(self, config: VoiceProviderConfig) -> Dict[str, Any]:
        model_id = self._voice_cfg.gemini_live_model
        if not model_id.startswith("models/"):
            model_id = f"models/{model_id}"

        setup_body: Dict[str, Any] = {
            "model": model_id,
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {
                            "voiceName": self._voice_cfg.gemini_live_voice_name
                        }
                    }
                },
            },
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
        }
        if config.system_instruction:
            setup_body["systemInstruction"] = {
                "parts": [{"text": config.system_instruction}]
            }
        return {"setup": setup_body}

    async def initialize(self, config: VoiceProviderConfig) -> None:
        if not self._api_key or not self._api_key.strip():
            raise VoiceProviderUnavailableError(
                "Configuration fournisseur vocal manquante côté serveur."
            )

        self._config = config
        self._closed = False
        headers = {"x-goog-api-key": self._api_key.strip()}

        try:
            self._ws = await asyncio.wait_for(
                self._ws_connect_fn(
                    self._voice_cfg.gemini_live_ws_base_url,
                    additional_headers=headers,
                ),
                timeout=self._voice_cfg.provider_connect_timeout_seconds,
            )
            setup_msg = json.dumps(self._build_setup_payload(config))
            await self._ws.send(setup_msg)

            raw_ack = await asyncio.wait_for(
                self._ws.recv(),
                timeout=self._voice_cfg.provider_connect_timeout_seconds,
            )
            ack_data = json.loads(raw_ack) if isinstance(raw_ack, (str, bytes)) else {}
            if "setupComplete" not in ack_data:
                raise VoiceProviderUnavailableError(
                    "Réponse d'initialisation Gemini Live invalide."
                )

            self._recv_task = asyncio.create_task(self._read_provider_loop())
            await self._enqueue_event(
                VoiceProviderEvent(
                    event_type="status",
                    metadata={"state": "ready", "provider": self.provider_name},
                )
            )
        except VoiceProviderUnavailableError:
            await self.close()
            raise
        except asyncio.TimeoutError as exc:
            await self.close()
            raise VoiceProviderUnavailableError(
                "Délai de connexion au fournisseur vocal dépassé."
            ) from exc
        except Exception as exc:
            await self.close()
            logger.warning("Échec initialisation GeminiLiveProvider: %s", type(exc).__name__)
            raise VoiceProviderUnavailableError(
                "Connexion au fournisseur vocal temporairement indisponible."
            ) from exc

    async def _enqueue_event(self, event: Optional[VoiceProviderEvent]) -> None:
        if self._event_queue.full():
            # Politique de backpressure bornée : retirer le plus ancien événement non critique
            try:
                self._event_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        await self._event_queue.put(event)

    async def _read_provider_loop(self) -> None:
        try:
            while not self._closed and self._ws is not None:
                raw = await self._ws.recv()
                if raw is None:
                    break
                data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
                if not isinstance(data, dict):
                    continue

                server_content = data.get("serverContent")
                if not isinstance(server_content, dict):
                    continue

                if server_content.get("interrupted") is True:
                    await self._enqueue_event(
                        VoiceProviderEvent(
                            event_type="interrupted",
                            metadata={"source": "provider_vad"},
                        )
                    )

                in_tr = server_content.get("inputTranscription")
                if isinstance(in_tr, dict) and in_tr.get("text"):
                    await self._enqueue_event(
                        VoiceProviderEvent(
                            event_type="transcript_user",
                            text=str(in_tr["text"]),
                            is_final=bool(in_tr.get("finished", False)),
                        )
                    )

                out_tr = server_content.get("outputTranscription")
                if isinstance(out_tr, dict) and out_tr.get("text"):
                    await self._enqueue_event(
                        VoiceProviderEvent(
                            event_type="transcript_assistant",
                            text=str(out_tr["text"]),
                            is_final=bool(out_tr.get("finished", False)),
                        )
                    )

                model_turn = server_content.get("modelTurn")
                if isinstance(model_turn, dict):
                    parts = model_turn.get("parts") or []
                    for part in parts:
                        if not isinstance(part, dict):
                            continue
                        inline = part.get("inlineData")
                        if isinstance(inline, dict) and inline.get("data"):
                            try:
                                pcm_bytes = base64.b64decode(inline["data"])
                            except Exception:
                                continue
                            await self._enqueue_event(
                                VoiceProviderEvent(
                                    event_type="audio",
                                    audio_bytes=pcm_bytes,
                                    metadata={
                                        "mime_type": inline.get(
                                            "mimeType",
                                            f"audio/pcm;rate={self._voice_cfg.output_sample_rate_hz}",
                                        )
                                    },
                                )
                            )
                        elif part.get("text"):
                            await self._enqueue_event(
                                VoiceProviderEvent(
                                    event_type="transcript_assistant",
                                    text=str(part["text"]),
                                    is_final=False,
                                )
                            )

                if server_content.get("turnComplete") is True:
                    await self._enqueue_event(
                        VoiceProviderEvent(event_type="turn_complete", is_final=True)
                    )
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            if not self._closed:
                logger.warning("Flux GeminiLiveProvider interrompu: %s", type(exc).__name__)
                await self._enqueue_event(
                    VoiceProviderEvent(
                        event_type="error",
                        text="Flux fournisseur vocal interrompu.",
                        metadata={"code": "VOICE_PROVIDER_STREAM_ERROR"},
                    )
                )
        finally:
            await self._enqueue_event(None)

    async def send_audio(self, audio_bytes: bytes) -> None:
        if self._closed or self._ws is None:
            raise VoiceProviderUnavailableError()
        if not audio_bytes:
            return
        if len(audio_bytes) > self._voice_cfg.max_audio_chunk_bytes:
            raise VoiceProtocolError("Chunk audio supérieur à la taille maximale autorisée.")

        rate = self._config.sample_rate_hz if self._config else self._voice_cfg.sample_rate_hz
        payload = {
            "realtimeInput": {
                "mediaChunks": [
                    {
                        "mimeType": f"audio/pcm;rate={rate}",
                        "data": base64.b64encode(audio_bytes).decode("ascii"),
                    }
                ]
            }
        }
        await self._ws.send(json.dumps(payload))

    async def send_control(
        self,
        event_type: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> None:
        if self._closed or self._ws is None:
            raise VoiceProviderUnavailableError()

        if event_type == "text" and payload and payload.get("text"):
            await self._ws.send(
                json.dumps({"realtimeInput": {"text": str(payload["text"])}})
            )

    async def receive_events(self) -> AsyncIterator[VoiceProviderEvent]:
        while True:
            item = await self._event_queue.get()
            if item is None:
                break
            yield item

    async def interrupt(self) -> None:
        if self._closed or self._ws is None:
            return
        # Envoie un signal clientContent vide/interruption côté tour et émet l'événement local
        await self._ws.send(json.dumps({"clientContent": {"turnComplete": True}}))
        await self._enqueue_event(
            VoiceProviderEvent(
                event_type="interrupted",
                metadata={"source": "client_interrupt"},
            )
        )

    async def close(self) -> None:
        self._closed = True
        if self._recv_task is not None and not self._recv_task.done():
            self._recv_task.cancel()
            try:
                await self._recv_task
            except asyncio.CancelledError:
                pass
        self._recv_task = None

        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
        await self._enqueue_event(None)
