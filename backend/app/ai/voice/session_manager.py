import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app.ai.voice.config import VoiceSettings, voice_settings
from app.ai.voice.errors import VoiceSessionConflictError, VoiceSessionNotFoundError
from app.ai.voice.models import VoiceSessionInfo, VoiceSessionState

logger = logging.getLogger(__name__)


class VoiceSessionManager:
    """
    Gestionnaire de sessions Live Voice en mémoire locale (1 session active max / utilisateur).

    Limite connue (multi-instances) :
    Cet état mémoire est isolé par processus/worker Uvicorn. En cas de déploiement
    multi-workers ou multi-instances, le verrou de session concurrente devra être
    délégué à un store partagé (ex. PostgreSQL advisory/table ou cache distribué).
    """

    def __init__(self, settings: VoiceSettings = voice_settings):
        self._settings = settings
        self._lock = asyncio.Lock()
        self._active_by_user: Dict[str, VoiceSessionInfo] = {}
        self._sessions_by_id: Dict[str, VoiceSessionInfo] = {}

    def _is_expired(self, session: VoiceSessionInfo, now: datetime) -> Optional[str]:
        if session.state == VoiceSessionState.ENDED:
            return "already_ended"
        elapsed_total = (now - session.created_at).total_seconds()
        if elapsed_total >= session.max_duration_seconds:
            return "max_duration_reached"
        elapsed_idle = (now - session.last_activity_at).total_seconds()
        if elapsed_idle >= self._settings.inactivity_timeout_seconds:
            return "inactivity_timeout"
        return None

    async def has_active_session(self, user_id: str) -> bool:
        async with self._lock:
            existing = self._active_by_user.get(user_id)
            if not existing:
                return False
            expired_reason = self._is_expired(existing, datetime.now(timezone.utc))
            if expired_reason:
                self._finalize_locked(existing, reason=expired_reason)
                return False
            return existing.state != VoiceSessionState.ENDED

    async def create_session(
        self,
        *,
        user_id: str,
        plan: str,
        max_duration_seconds: Optional[int] = None,
        language: str = "fr",
        conversation_id: Optional[str] = None,
    ) -> VoiceSessionInfo:
        async with self._lock:
            now = datetime.now(timezone.utc)
            existing = self._active_by_user.get(user_id)
            if existing is not None:
                expired_reason = self._is_expired(existing, now)
                if expired_reason:
                    self._finalize_locked(existing, reason=expired_reason)
                elif existing.state != VoiceSessionState.ENDED:
                    raise VoiceSessionConflictError()

            session_id = f"vs_{uuid.uuid4().hex}"
            max_dur = max_duration_seconds or self._settings.max_session_duration_seconds
            info = VoiceSessionInfo(
                session_id=session_id,
                user_id=user_id,
                plan=plan,
                state=VoiceSessionState.READY,
                language=language,
                conversation_id=conversation_id,
                created_at=now,
                last_activity_at=now,
                max_duration_seconds=max_dur,
            )
            self._active_by_user[user_id] = info
            self._sessions_by_id[session_id] = info
            logger.info("Session vocale créée: %s (plan=%s)", session_id, plan)
            return info

    async def get_session(self, session_id: str) -> Optional[VoiceSessionInfo]:
        async with self._lock:
            return self._sessions_by_id.get(session_id)

    async def touch_session(
        self,
        session_id: str,
        *,
        state: Optional[VoiceSessionState] = None,
        is_muted: Optional[bool] = None,
        language: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> VoiceSessionInfo:
        async with self._lock:
            session = self._sessions_by_id.get(session_id)
            if session is None or session.state == VoiceSessionState.ENDED:
                raise VoiceSessionNotFoundError()

            now = datetime.now(timezone.utc)
            expired_reason = self._is_expired(session, now)
            if expired_reason:
                self._finalize_locked(session, reason=expired_reason)
                raise VoiceSessionNotFoundError(
                    f"Session vocale expirée ({expired_reason})."
                )

            session.last_activity_at = now
            if state is not None and state != VoiceSessionState.ENDED:
                session.state = state
            if is_muted is not None:
                session.is_muted = is_muted
            if language is not None:
                session.language = language
            if conversation_id is not None:
                session.conversation_id = conversation_id
            return session

    async def end_session(
        self,
        user_id: str,
        session_id: str,
        *,
        reason: str = "client_ended",
    ) -> Optional[VoiceSessionInfo]:
        async with self._lock:
            session = self._sessions_by_id.get(session_id)
            if session is None or session.user_id != user_id:
                return None
            if session.state != VoiceSessionState.ENDED:
                self._finalize_locked(session, reason=reason)
            return session

    async def cleanup_expired_sessions(self) -> List[str]:
        async with self._lock:
            now = datetime.now(timezone.utc)
            cleaned: List[str] = []
            for user_id, session in list(self._active_by_user.items()):
                expired_reason = self._is_expired(session, now)
                if expired_reason:
                    self._finalize_locked(session, reason=expired_reason)
                    cleaned.append(session.session_id)
            return cleaned

    def _finalize_locked(self, session: VoiceSessionInfo, *, reason: str) -> None:
        session.state = VoiceSessionState.ENDED
        session.ended_at = datetime.now(timezone.utc)
        session.end_reason = reason
        active = self._active_by_user.get(session.user_id)
        if active is not None and active.session_id == session.session_id:
            del self._active_by_user[session.user_id]
        logger.info("Session vocale terminée: %s (raison=%s)", session.session_id, reason)


voice_session_manager = VoiceSessionManager()
