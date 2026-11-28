"""Module socle Live Voice pour SD CHAT AI (Mission 2.1)."""

from app.ai.voice.base_provider import BaseVoiceProvider
from app.ai.voice.config import VoiceSettings, voice_settings
from app.ai.voice.gemini_live_provider import GeminiLiveProvider
from app.ai.voice.errors import (
    VoiceAuthError,
    VoiceError,
    VoiceProtocolError,
    VoiceProviderUnavailableError,
    VoiceQuotaExceededError,
    VoiceSessionConflictError,
    VoiceSessionNotFoundError,
)
from app.ai.voice.models import (
    VoiceClientMessage,
    VoiceClientMessageType,
    VoiceProviderConfig,
    VoiceProviderEvent,
    VoiceQuotaSnapshot,
    VoiceServerMessage,
    VoiceServerMessageType,
    VoiceSessionInfo,
    VoiceSessionState,
)
from app.ai.voice.quota_guard import InMemoryVoiceUsageStore, VoiceQuotaGuard, VoiceUsageStore
from app.ai.voice.session_manager import VoiceSessionManager, voice_session_manager

__all__ = [
    "BaseVoiceProvider",
    "GeminiLiveProvider",
    "InMemoryVoiceUsageStore",
    "VoiceAuthError",
    "VoiceClientMessage",
    "VoiceClientMessageType",
    "VoiceError",
    "VoiceProtocolError",
    "VoiceProviderConfig",
    "VoiceProviderEvent",
    "VoiceProviderUnavailableError",
    "VoiceQuotaExceededError",
    "VoiceQuotaGuard",
    "VoiceQuotaSnapshot",
    "VoiceServerMessage",
    "VoiceServerMessageType",
    "VoiceSessionConflictError",
    "VoiceSessionInfo",
    "VoiceSessionManager",
    "VoiceSessionNotFoundError",
    "VoiceSessionState",
    "VoiceSettings",
    "VoiceUsageStore",
    "voice_session_manager",
    "voice_settings",
]
