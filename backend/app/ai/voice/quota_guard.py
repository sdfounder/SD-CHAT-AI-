from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

from app.ai.gateway.plan_engine import PlanEngine
from app.ai.voice.config import VoiceSettings, voice_settings
from app.ai.voice.errors import VoiceQuotaExceededError, VoiceSessionConflictError
from app.ai.voice.models import VoiceQuotaSnapshot
from app.ai.voice.session_manager import VoiceSessionManager, voice_session_manager
from app.services.quota_service import QuotaService


class VoiceUsageStore(ABC):
    """Interface abstraite de suivi des secondes vocales journalières."""

    @property
    @abstractmethod
    def is_persistent(self) -> bool:
        """Indique si le stockage est persisté en base de données."""

    @abstractmethod
    def get_used_seconds(self, user_id: str) -> int:
        """Retourne le nombre de secondes vocales consommées aujourd'hui (UTC)."""

    @abstractmethod
    def add_used_seconds(self, user_id: str, seconds: int) -> int:
        """Ajoute des secondes consommées (uniquement lors d'un traitement vocal réel)."""


class InMemoryVoiceUsageStore(VoiceUsageStore):
    """
    Store mémoire provisoire pour la Mission 2.1.
    Ne prétend pas être persistant entre redémarrages ; aucune consommation
    fictive n'est enregistrée sans traitement vocal réel.
    """

    def __init__(self):
        self._usage: Dict[Tuple[str, str], int] = {}

    @property
    def is_persistent(self) -> bool:
        return False

    @staticmethod
    def _today_key() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def get_used_seconds(self, user_id: str) -> int:
        return self._usage.get((user_id, self._today_key()), 0)

    def add_used_seconds(self, user_id: str, seconds: int) -> int:
        if seconds <= 0:
            return self.get_used_seconds(user_id)
        key = (user_id, self._today_key())
        new_val = self._usage.get(key, 0) + int(seconds)
        self._usage[key] = new_val
        return new_val


class VoiceQuotaGuard:
    """
    Contrôleur isolé des quotas et limites Live Voice.
    Réutilise PlanEngine et QuotaService pour résoudre le plan utilisateur,
    sans modifier les quotas de chat textuel existants.
    """

    def __init__(
        self,
        *,
        settings: VoiceSettings = voice_settings,
        usage_store: Optional[VoiceUsageStore] = None,
        session_manager: Optional[VoiceSessionManager] = None,
    ):
        self._settings = settings
        self._usage_store = usage_store or InMemoryVoiceUsageStore()
        self._session_manager = session_manager or voice_session_manager

    def resolve_user_plan(self, user_id: str, fallback_tier: str = "free") -> str:
        try:
            entitlement = QuotaService.get_user_entitlement(user_id)
            return PlanEngine.normalize_plan(entitlement.get("plan"))
        except Exception:
            return PlanEngine.normalize_plan(fallback_tier)

    def get_quota_snapshot(self, user_id: str, *, plan_override: Optional[str] = None) -> VoiceQuotaSnapshot:
        plan = PlanEngine.normalize_plan(plan_override) if plan_override else self.resolve_user_plan(user_id)
        daily_limit = self._settings.daily_voice_seconds_by_plan.get(plan, 120)
        max_session = self._settings.max_session_seconds_by_plan.get(plan, 120)
        used = self._usage_store.get_used_seconds(user_id)
        remaining = max(0, daily_limit - used)
        return VoiceQuotaSnapshot(
            plan=plan,
            daily_limit_seconds=daily_limit,
            used_seconds=used,
            remaining_seconds=remaining,
            max_session_seconds=min(max_session, remaining) if remaining > 0 else 0,
            is_persistent=self._usage_store.is_persistent,
        )

    async def authorize_session_open(
        self,
        user_id: str,
        *,
        plan_override: Optional[str] = None,
    ) -> VoiceQuotaSnapshot:
        if not self._settings.enabled:
            raise VoiceQuotaExceededError(
                "Le mode Live Voice est actuellement désactivé.",
                code="VOICE_DISABLED",
            )

        if await self._session_manager.has_active_session(user_id):
            raise VoiceSessionConflictError()

        snapshot = self.get_quota_snapshot(user_id, plan_override=plan_override)
        if snapshot.remaining_seconds <= 0:
            raise VoiceQuotaExceededError(
                f"Quota vocal journalier atteint pour le plan {snapshot.plan.upper()}."
            )
        return snapshot
