from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class VoiceSessionState(str, Enum):
    CONNECTING = "connecting"
    READY = "ready"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ENDED = "ended"
    ERROR = "error"


class VoiceClientMessageType(str, Enum):
    START = "start"
    CONFIG = "config"
    AUDIO = "audio"
    AUDIO_CHUNK = "audio_chunk"
    MUTE = "mute"
    UNMUTE = "unmute"
    INTERRUPT = "interrupt"
    PING = "ping"
    END_SESSION = "end_session"


class VoiceServerMessageType(str, Enum):
    SESSION_READY = "session_ready"
    STATUS = "status"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    TRANSCRIPT = "transcript"
    TRANSCRIPT_PARTIAL = "transcript_partial"
    TRANSCRIPT_FINAL = "transcript_final"
    ASSISTANT_TRANSCRIPT = "assistant_transcript"
    AUDIO = "audio"
    AUDIO_CHUNK = "audio_chunk"
    INTERRUPTED = "interrupted"
    ERROR = "error"
    QUOTA = "quota"
    PONG = "pong"
    SESSION_END = "session_end"


class VoiceClientMessage(BaseModel):
    """Message entrant envoyé par le client mobile/web sur le WebSocket vocal."""

    type: VoiceClientMessageType
    payload: Dict[str, Any] = Field(default_factory=dict)


class VoiceServerMessage(BaseModel):
    """Message sortant envoyé par le backend FastAPI au client."""

    type: VoiceServerMessageType
    session_id: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class VoiceQuotaSnapshot(BaseModel):
    """Instantané des limites et droits vocaux pour le plan utilisateur."""

    plan: str
    daily_limit_seconds: int
    used_seconds: int
    remaining_seconds: int
    max_session_seconds: int
    is_persistent: bool = False  # Explicite en Mission 2.1 (suivi mémoire uniquement)


class VoiceSessionInfo(BaseModel):
    """Métadonnées d'une session Live Voice gérée par VoiceSessionManager."""

    session_id: str
    user_id: str
    plan: str
    state: VoiceSessionState = VoiceSessionState.READY
    is_muted: bool = False
    conversation_id: Optional[str] = None
    language: str = "fr"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    ended_at: Optional[datetime] = None
    end_reason: Optional[str] = None
    max_duration_seconds: int = 300


class VoiceProviderConfig(BaseModel):
    """Paramètres d'initialisation passés au BaseVoiceProvider (sans secrets)."""

    session_id: str
    user_id: str
    language: str = "fr"
    sample_rate_hz: int = 16000
    channels: int = 1
    system_instruction: Optional[str] = None


class VoiceProviderEvent(BaseModel):
    """Événement normalisé émis par un fournisseur vocal."""

    event_type: str  # "status", "transcript", "audio", "error", "done"
    text: Optional[str] = None
    audio_bytes: Optional[bytes] = None
    is_final: bool = False
    metadata: Dict[str, Any] = Field(default_factory=dict)
