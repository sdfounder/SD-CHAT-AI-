from typing import Dict
from pydantic import BaseModel, Field


class VoiceSettings(BaseModel):
    """Configuration du socle Live Voice (sans secrets ni clés API)."""

    enabled: bool = Field(default=True)
    sample_rate_hz: int = Field(default=16000, ge=8000, le=48000)
    output_sample_rate_hz: int = Field(default=24000, ge=8000, le=48000)
    channels: int = Field(default=1, ge=1, le=2)
    max_concurrent_sessions_per_user: int = Field(default=1, ge=1, le=1)
    inactivity_timeout_seconds: int = Field(default=45, ge=5, le=300)
    max_session_duration_seconds: int = Field(default=300, ge=30, le=3600)
    max_control_message_bytes: int = Field(default=16384, ge=1024, le=131072)
    max_audio_chunk_bytes: int = Field(default=65536, ge=1024, le=262144)
    outbound_queue_maxsize: int = Field(default=64, ge=8, le=512)
    provider_connect_timeout_seconds: float = Field(default=10.0, ge=2.0, le=30.0)
    ws_handshake_rate_limit_per_minute: int = Field(default=20, ge=1, le=120)

    # Configuration Gemini Live API (BidiGenerateContent WebSocket v1beta)
    gemini_live_ws_base_url: str = Field(
        default="wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
    )
    gemini_live_model: str = Field(default="gemini-2.5-flash-native-audio-preview-12-2025")
    gemini_live_voice_name: str = Field(default="Puck")

    # Seuils provisoires de secondes vocales journalières par plan SD (Mission 2.1)
    daily_voice_seconds_by_plan: Dict[str, int] = Field(
        default_factory=lambda: {
            "free": 120,      # 2 min / jour
            "premium": 900,   # 15 min / jour
            "vip": 2700,      # 45 min / jour
            "black": 7200,    # 120 min / jour
        }
    )

    # Durée maximale d'une session selon le plan SD
    max_session_seconds_by_plan: Dict[str, int] = Field(
        default_factory=lambda: {
            "free": 120,      # 2 min / session
            "premium": 300,   # 5 min / session
            "vip": 600,       # 10 min / session
            "black": 1200,    # 20 min / session
        }
    )


voice_settings = VoiceSettings()
