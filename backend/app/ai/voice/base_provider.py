from abc import ABC, abstractmethod
from typing import Any, AsyncIterator, Dict, Optional

from app.ai.voice.models import VoiceProviderConfig, VoiceProviderEvent


class BaseVoiceProvider(ABC):
    """
    Contrat abstrait pour tout fournisseur Live Voice (Gemini Live API, pipeline modulaire STT/LLM/TTS, etc.).
    Aucune implémentation externe réelle n'est connectée durant la Mission 2.1.
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identifiant unique du fournisseur vocal (ex: 'gemini_live')."""

    @abstractmethod
    async def initialize(self, config: VoiceProviderConfig) -> None:
        """Initialise la session côté fournisseur."""

    @abstractmethod
    async def send_audio(self, audio_bytes: bytes) -> None:
        """Transmet un chunk audio PCM au fournisseur."""

    @abstractmethod
    async def send_control(
        self,
        event_type: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Transmet un signal de contrôle (config, mute, end_of_turn)."""

    @abstractmethod
    def receive_events(self) -> AsyncIterator[VoiceProviderEvent]:
        """Flux asynchrone des événements (audio, transcript, status, error) du fournisseur."""

    @abstractmethod
    async def interrupt(self) -> None:
        """Interrompt immédiatement la réponse audio en cours (barge-in)."""

    @abstractmethod
    async def close(self) -> None:
        """Ferme proprement la connexion fournisseur et libère les ressources."""
