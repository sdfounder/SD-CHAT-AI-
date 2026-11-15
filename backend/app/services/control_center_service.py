import json
import logging
import re
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple

from fastapi import HTTPException, status

from app.database.connection import db_manager
from app.services.admin_service import AdminService
from app.ai.models_catalog import ModelsCatalog
from app.schemas.admin_schemas import (
    ControlCenterApplicationUpdate,
    ControlCenterFeaturesUpdate,
    ControlCenterAiGatewayUpdate,
    ControlCenterPlanLimitsUpdate,
    ControlCenterFullResponse,
    AdminAuditLogItem,
)
from app.schemas.settings_schemas import (
    AppRemoteConfigResponse,
    AppVersionCheckResponse,
)

logger = logging.getLogger(__name__)

OFFICIAL_SUPPORT_EMAIL = "support@sd.media"
OFFICIAL_PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.sd.chat.sd_chat_ai"


def _parse_semver(v: str) -> Tuple[int, int, int]:
    """Extrait le tuple (major, minor, patch) d'une chaîne sémantique."""
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", v.strip())
    if not m:
        return (1, 0, 0)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _is_version_lower(v1: str, v2: str) -> bool:
    """Retourne True si v1 < v2 selon la spécification SemVer."""
    return _parse_semver(v1) < _parse_semver(v2)


class ControlCenterService:
    """
    Service central de contrôle opérationnel et configuration à distance (MISSION 06).
    Gestion dynamique sans nouvelle publication mobile, traçabilité et validation stricte.
    """

    @classmethod
    def _get_all_settings_map(cls, conn: Any = None) -> Dict[str, Any]:
        """Charge l'ensemble des paramètres système en une seule requête."""
        def _fetch(c):
            rows = c.run("SELECT key, value FROM public.system_settings")
            res: Dict[str, Any] = {}
            for r in rows:
                k, v = r
                if isinstance(v, str):
                    try:
                        v = json.loads(v)
                    except Exception:
                        pass
                res[k] = v
            return res

        if conn is not None:
            return _fetch(conn)
        with db_manager.connect() as c:
            return _fetch(c)

    @classmethod
    def get_setting(cls, key: str, default: Any = None, conn: Any = None) -> Any:
        """Récupère la valeur désérialisée d'un paramètre système."""
        def _exec(c):
            row = c.run("SELECT value FROM public.system_settings WHERE key = :k LIMIT 1", k=key)
            if row and row[0][0] is not None:
                val = row[0][0]
                if isinstance(val, str):
                    try:
                        return json.loads(val)
                    except Exception:
                        return val
                return val
            return default

        if conn is not None:
            return _exec(conn)
        with db_manager.connect() as c:
            return _exec(c)

    @classmethod
    def set_setting(cls, key: str, value: Any, admin_id: Optional[str] = None, conn: Any = None) -> None:
        """Enregistre un paramètre dans public.system_settings."""
        val_json = json.dumps(value) if isinstance(value, (dict, list, bool, int, float)) else json.dumps(value)
        query = """
        INSERT INTO public.system_settings (key, value, updated_at, updated_by)
        VALUES (:k, CAST(:v AS jsonb), NOW(), :admin_id)
        ON CONFLICT (key) DO UPDATE SET
            value = EXCLUDED.value,
            updated_at = NOW(),
            updated_by = EXCLUDED.updated_by
        """
        if conn is not None:
            conn.run(query, k=key, v=val_json, admin_id=admin_id)
        else:
            with db_manager.connect() as c:
                c.run(query, k=key, v=val_json, admin_id=admin_id)

    @classmethod
    def get_full_control_center(cls) -> ControlCenterFullResponse:
        """Retourne la totalité de la configuration opérationnelle pour le dashboard."""
        now = datetime.now(timezone.utc)
        with db_manager.connect() as conn:
            # 1. Tous les paramètres système
            rows_settings = conn.run("SELECT key, value, updated_at, updated_by FROM public.system_settings")
            settings_map: Dict[str, Any] = {}
            for r in rows_settings:
                k, v, u_at, u_by = r
                if isinstance(v, str):
                    try:
                        v = json.loads(v)
                    except Exception:
                        pass
                settings_map[k] = {
                    "value": v,
                    "updated_at": u_at.isoformat() if u_at else None,
                    "updated_by": u_by,
                }

            # 2. Forfaits & Entitlements
            rows_plans = conn.run(
                """
                SELECT id, name, price_monthly_cents, ai_queries_limit, ocr_pages_limit, is_active, features
                FROM public.plans
                ORDER BY price_monthly_cents ASC
                """
            )
            plans_list: List[Dict[str, Any]] = []
            for p in rows_plans:
                feats = p[6] if isinstance(p[6], dict) else (json.loads(p[6]) if isinstance(p[6], str) else {})
                plans_list.append({
                    "id": p[0],
                    "name": p[1],
                    "price_monthly_cents": p[2],
                    "price_monthly_eur": round(p[2] / 100.0, 2),
                    "ai_queries_limit": p[3],
                    "ocr_pages_limit": p[4],
                    "is_active": bool(p[5]),
                    "features": feats,
                })

            # 3. Piste d'audit récente liée à la configuration
            rows_audit = conn.run(
                """
                SELECT id, admin_id, action, target_type, target_id, details, created_at
                FROM public.admin_audit_logs
                WHERE target_type IN ('settings', 'control_center', 'plan', 'ai_gateway')
                   OR action LIKE 'CONTROL_CENTER_%'
                   OR action LIKE 'PLAN_%'
                ORDER BY created_at DESC
                LIMIT 25
                """
            )
            audit_items: List[AdminAuditLogItem] = []
            for a in rows_audit:
                det = a[5] if isinstance(a[5], dict) else {}
                audit_items.append(
                    AdminAuditLogItem(
                        id=str(a[0]),
                        admin_id=a[1],
                        action=a[2],
                        target_type=a[3],
                        target_id=a[4],
                        details=det,
                        created_at=a[6],
                    )
                )

        # Regroupement par catégories
        app_data = {
            "maintenance_mode": settings_map.get("maintenance_mode", {"value": {"enabled": False, "message": ""}}),
            "registrations_open": settings_map.get("registrations_open", {"value": {"enabled": True}}),
            "min_app_version": settings_map.get("min_app_version", {"value": {"version": "1.0.0", "force_update": False}}),
            "recommended_app_version": settings_map.get("recommended_app_version", {"value": {"version": "1.0.0", "release_notes": ""}}),
            "global_announcement": settings_map.get("global_announcement", {"value": {"enabled": False, "title": "", "message": "", "type": "info"}}),
        }

        features_data = settings_map.get("feature_flags", {
            "value": {
                "voice_dictation_enabled": True,
                "attachments_enabled": True,
                "web_search_enabled": False,
                "multimodal_vision_enabled": True,
                "export_conversations_enabled": True,
                "dark_mode_aura_obsidian": True,
            }
        })

        ai_gateway_data = settings_map.get("ai_gateway_config", {
            "value": {
                "default_model": "gemini-3.8-flash",
                "fallback_chain": ["gemini-3.8-flash", "gpt-4o-mini", "claude-3-5-haiku-20241022"],
                "auto_fallback_enabled": True,
                "rate_limit_rpm_free": 15,
                "rate_limit_rpm_premium": 60,
                "max_attachment_size_mb": 10,
            }
        })

        return ControlCenterFullResponse(
            application=app_data,
            features=features_data,
            ai_gateway=ai_gateway_data,
            plans=plans_list,
            audit_trail=audit_items,
            last_evaluated_at=now,
        )

    # ====================================================================
    # MODIFICATIONS SÉCURISÉES DE CONFIGURATION AVEC AUDIT
    # ====================================================================

    @classmethod
    def update_application_settings(
        cls,
        admin_id: str,
        payload: ControlCenterApplicationUpdate,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met à jour les paramètres de l'application (maintenance, versions, annonce)."""
        modified: List[str] = []
        with db_manager.connect() as conn:
            settings_map = cls._get_all_settings_map(conn)

            # 1. Mode Maintenance
            if payload.maintenance_enabled is not None or payload.maintenance_message is not None:
                old_maint = settings_map.get("maintenance_mode", {"enabled": False, "message": ""})
                if not isinstance(old_maint, dict):
                    old_maint = {"enabled": False, "message": ""}
                new_maint = {
                    "enabled": payload.maintenance_enabled if payload.maintenance_enabled is not None else old_maint.get("enabled", False),
                    "message": payload.maintenance_message.strip() if payload.maintenance_message is not None else old_maint.get("message", ""),
                }
                if new_maint != old_maint:
                    cls.set_setting("maintenance_mode", new_maint, admin_id, conn=conn)
                    AdminService.log_audit(
                        admin_id=admin_id,
                        action="CONTROL_CENTER_MAINTENANCE_UPDATE",
                        target_type="control_center",
                        target_id="maintenance_mode",
                        details={"old_value": old_maint, "new_value": new_maint, "comment": payload.comment},
                        ip_address=ip_address,
                        conn=conn,
                    )
                    modified.append("maintenance_mode")

            # 2. Inscriptions Ouvertes
            if payload.registrations_open is not None:
                old_reg = settings_map.get("registrations_open", {"enabled": True})
                if not isinstance(old_reg, dict):
                    old_reg = {"enabled": True}
                new_reg = {"enabled": payload.registrations_open}
                if new_reg != old_reg:
                    cls.set_setting("registrations_open", new_reg, admin_id, conn=conn)
                    AdminService.log_audit(
                        admin_id=admin_id,
                        action="CONTROL_CENTER_REGISTRATIONS_UPDATE",
                        target_type="control_center",
                        target_id="registrations_open",
                        details={"old_value": old_reg, "new_value": new_reg, "comment": payload.comment},
                        ip_address=ip_address,
                        conn=conn,
                    )
                    modified.append("registrations_open")

            # 3. Version minimale requise
            if payload.min_version is not None or payload.force_update is not None:
                old_min = settings_map.get("min_app_version", {"version": "1.0.0", "force_update": False})
                if not isinstance(old_min, dict):
                    old_min = {"version": "1.0.0", "force_update": False}
                new_min = {
                    "version": payload.min_version.strip() if payload.min_version is not None else old_min.get("version", "1.0.0"),
                    "force_update": payload.force_update if payload.force_update is not None else old_min.get("force_update", False),
                }
                if new_min != old_min:
                    cls.set_setting("min_app_version", new_min, admin_id, conn=conn)
                    AdminService.log_audit(
                        admin_id=admin_id,
                        action="CONTROL_CENTER_MIN_VERSION_UPDATE",
                        target_type="control_center",
                        target_id="min_app_version",
                        details={"old_value": old_min, "new_value": new_min, "comment": payload.comment},
                        ip_address=ip_address,
                        conn=conn,
                    )
                    modified.append("min_app_version")

            # 4. Version recommandée & Notes de version
            if payload.recommended_version is not None or payload.release_notes is not None:
                old_rec = settings_map.get("recommended_app_version", {"version": "1.0.0", "release_notes": ""})
                if not isinstance(old_rec, dict):
                    old_rec = {"version": "1.0.0", "release_notes": ""}
                new_rec = {
                    "version": payload.recommended_version.strip() if payload.recommended_version is not None else old_rec.get("version", "1.0.0"),
                    "release_notes": payload.release_notes.strip() if payload.release_notes is not None else old_rec.get("release_notes", ""),
                }
                if new_rec != old_rec:
                    cls.set_setting("recommended_app_version", new_rec, admin_id, conn=conn)
                    AdminService.log_audit(
                        admin_id=admin_id,
                        action="CONTROL_CENTER_RECOMMENDED_VERSION_UPDATE",
                        target_type="control_center",
                        target_id="recommended_app_version",
                        details={"old_value": old_rec, "new_value": new_rec, "comment": payload.comment},
                        ip_address=ip_address,
                        conn=conn,
                    )
                    modified.append("recommended_app_version")

            # 5. Annonce Globale
            if (payload.announcement_enabled is not None or
                payload.announcement_title is not None or
                payload.announcement_message is not None or
                payload.announcement_type is not None):
                old_ann = settings_map.get("global_announcement", {"enabled": False, "title": "", "message": "", "type": "info"})
                if not isinstance(old_ann, dict):
                    old_ann = {"enabled": False, "title": "", "message": "", "type": "info"}
                new_ann = {
                    "enabled": payload.announcement_enabled if payload.announcement_enabled is not None else old_ann.get("enabled", False),
                    "title": payload.announcement_title.strip() if payload.announcement_title is not None else old_ann.get("title", ""),
                    "message": payload.announcement_message.strip() if payload.announcement_message is not None else old_ann.get("message", ""),
                    "type": payload.announcement_type if payload.announcement_type is not None else old_ann.get("type", "info"),
                }
                if new_ann != old_ann:
                    cls.set_setting("global_announcement", new_ann, admin_id, conn=conn)
                    AdminService.log_audit(
                        admin_id=admin_id,
                        action="CONTROL_CENTER_ANNOUNCEMENT_UPDATE",
                        target_type="control_center",
                        target_id="global_announcement",
                        details={"old_value": old_ann, "new_value": new_ann, "comment": payload.comment},
                        ip_address=ip_address,
                        conn=conn,
                    )
                    modified.append("global_announcement")

        return {"success": True, "modified_keys": modified}

    @classmethod
    def update_feature_flags(
        cls,
        admin_id: str,
        payload: ControlCenterFeaturesUpdate,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Active ou désactive des fonctionnalités à distance pour tous les clients mobiles."""
        with db_manager.connect() as conn:
            old_flags = cls.get_setting("feature_flags", {}, conn=conn)
            if not isinstance(old_flags, dict):
                old_flags = {}
            new_flags = dict(old_flags)
            new_flags.update(payload.flags)

            cls.set_setting("feature_flags", new_flags, admin_id, conn=conn)
            AdminService.log_audit(
                admin_id=admin_id,
                action="CONTROL_CENTER_FEATURE_FLAGS_UPDATE",
                target_type="control_center",
                target_id="feature_flags",
                details={"old_value": old_flags, "new_value": new_flags, "comment": payload.comment},
                ip_address=ip_address,
                conn=conn,
            )
            return {"success": True, "feature_flags": new_flags}

    @classmethod
    def update_ai_gateway_config(
        cls,
        admin_id: str,
        payload: ControlCenterAiGatewayUpdate,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Configure le modèle par défaut, la chaîne de secours et les limites de débit."""
        # Validation du modèle par défaut
        if payload.default_model is not None:
            if not ModelsCatalog.is_model_valid_and_active(payload.default_model):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Le modèle '{payload.default_model}' n'existe pas ou n'est pas marqué actif dans le catalogue officiel.",
                )

        # Validation de la chaîne de repli
        if payload.fallback_chain is not None:
            for m in payload.fallback_chain:
                if not ModelsCatalog.get_model_info(m):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Le modèle de secours '{m}' est introuvable dans le catalogue officiel.",
                    )

        with db_manager.connect() as conn:
            old_cfg = cls.get_setting("ai_gateway_config", {
                "default_model": "gemini-3.8-flash",
                "fallback_chain": ["gemini-3.8-flash", "gpt-4o-mini", "claude-3-5-haiku-20241022"],
                "auto_fallback_enabled": True,
                "rate_limit_rpm_free": 15,
                "rate_limit_rpm_premium": 60,
                "max_attachment_size_mb": 10,
            }, conn=conn)
            if not isinstance(old_cfg, dict):
                old_cfg = {}

            new_cfg = dict(old_cfg)
            if payload.default_model is not None:
                new_cfg["default_model"] = payload.default_model
            if payload.fallback_chain is not None:
                new_cfg["fallback_chain"] = payload.fallback_chain
            if payload.auto_fallback_enabled is not None:
                new_cfg["auto_fallback_enabled"] = payload.auto_fallback_enabled
            if payload.rate_limit_rpm_free is not None:
                new_cfg["rate_limit_rpm_free"] = payload.rate_limit_rpm_free
            if payload.rate_limit_rpm_premium is not None:
                new_cfg["rate_limit_rpm_premium"] = payload.rate_limit_rpm_premium
            if payload.max_attachment_size_mb is not None:
                new_cfg["max_attachment_size_mb"] = payload.max_attachment_size_mb

            cls.set_setting("ai_gateway_config", new_cfg, admin_id, conn=conn)
            AdminService.log_audit(
                admin_id=admin_id,
                action="CONTROL_CENTER_AI_GATEWAY_CONFIG_UPDATE",
                target_type="control_center",
                target_id="ai_gateway_config",
                details={"old_value": old_cfg, "new_value": new_cfg, "comment": payload.comment},
                ip_address=ip_address,
                conn=conn,
            )
            return {"success": True, "ai_gateway_config": new_cfg}

    @classmethod
    def update_plan_limits(
        cls,
        admin_id: str,
        payload: ControlCenterPlanLimitsUpdate,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Met à jour les limites d'un forfait (requêtes IA, quotas OCR, activation).
        Ne modifie JAMAIS le prix ni les abonnements en cours sans confirmation.
        """
        with db_manager.connect() as conn:
            existing = conn.run(
                "SELECT id, name, ai_queries_limit, ocr_pages_limit, is_active FROM public.plans WHERE id = :pid",
                pid=payload.plan_id,
            )
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Plan '{payload.plan_id}' introuvable.")

            p_id, p_name, old_queries, old_ocr, old_active = existing[0]

            updates = []
            params: Dict[str, Any] = {"pid": payload.plan_id}

            new_queries = old_queries
            new_ocr = old_ocr
            new_active = old_active

            if payload.ai_queries_limit is not None:
                updates.append("ai_queries_limit = :queries")
                params["queries"] = payload.ai_queries_limit
                new_queries = payload.ai_queries_limit

            if payload.ocr_pages_limit is not None:
                updates.append("ocr_pages_limit = :ocr")
                params["ocr"] = payload.ocr_pages_limit
                new_ocr = payload.ocr_pages_limit

            if payload.is_active is not None:
                updates.append("is_active = :active")
                params["active"] = payload.is_active
                new_active = payload.is_active

            if updates:
                set_sql = ", ".join(updates)
                conn.run(f"UPDATE public.plans SET {set_sql} WHERE id = :pid", **params)

            old_val = {"ai_queries_limit": old_queries, "ocr_pages_limit": old_ocr, "is_active": old_active}
            new_val = {"ai_queries_limit": new_queries, "ocr_pages_limit": new_ocr, "is_active": new_active}

            AdminService.log_audit(
                admin_id=admin_id,
                action="CONTROL_CENTER_PLAN_LIMITS_UPDATE",
                target_type="plan",
                target_id=payload.plan_id,
                details={
                    "plan_name": p_name,
                    "old_limits": old_val,
                    "new_limits": new_val,
                    "comment": payload.comment,
                },
                ip_address=ip_address,
                conn=conn,
            )

        return {
            "success": True,
            "plan_id": payload.plan_id,
            "plan_name": p_name,
            "before": old_val,
            "after": new_val,
        }

    # ====================================================================
    # CONFIGURATION DISTANTE MOBILE (ENDPOINT PUBLIC NON SECRET)
    # ====================================================================

    @classmethod
    def get_public_remote_config(cls) -> AppRemoteConfigResponse:
        """
        Fournit la configuration applicative à distance pour les clients mobiles Flutter.
        ZÉRO secret, ZÉRO clé API, ZÉRO données privées.
        """
        now = datetime.now(timezone.utc)

        with db_manager.connect() as conn:
            settings_map = cls._get_all_settings_map(conn)
            rows_p = conn.run(
                "SELECT id, name, price_monthly_cents, ai_queries_limit, ocr_pages_limit, is_active FROM public.plans WHERE is_active = true ORDER BY price_monthly_cents ASC"
            )

        maint = settings_map.get("maintenance_mode", {"enabled": False, "message": "SD CHAT AI est en maintenance temporaire."})
        reg = settings_map.get("registrations_open", {"enabled": True})
        min_v = settings_map.get("min_app_version", {"version": "1.0.0", "force_update": False})
        rec_v = settings_map.get("recommended_app_version", {"version": "1.0.0", "release_notes": "Version officielle stable."})
        ann = settings_map.get("global_announcement", {"enabled": False, "title": "", "message": "", "type": "info"})
        flags = settings_map.get("feature_flags", {
            "voice_dictation_enabled": True,
            "attachments_enabled": True,
            "web_search_enabled": False,
            "multimodal_vision_enabled": True,
            "export_conversations_enabled": True,
            "dark_mode_aura_obsidian": True,
        })
        ai_cfg = settings_map.get("ai_gateway_config", {"default_model": "gemini-3.8-flash"})

        # Modèles actifs publics (sans tarifs ni secrets d'API)
        active_models = []
        for m in ModelsCatalog.list_active_models():
            active_models.append({
                "model_id": m["model_id"],
                "display_name": m["display_name"],
                "provider": m["provider"],
                "min_plan": m.get("min_plan", "free"),
                "supports_streaming": m.get("supports_streaming", True),
                "supports_attachments": m.get("supports_attachments", True),
                "context_window_tokens": m.get("context_window_tokens", 128000),
                "description": m.get("description", ""),
            })

        # Forfaits publics
        public_plans = []
        for rp in rows_p:
            public_plans.append({
                "id": rp[0],
                "name": rp[1],
                "price_monthly_cents": rp[2],
                "ai_queries_limit": rp[3],
                "ocr_pages_limit": rp[4],
            })

        return AppRemoteConfigResponse(
            app_name="SD CHAT AI",
            slogan="SD — Build the Future with AI",
            creator="Sekou Diaby",
            environment="production",
            maintenance_mode=maint if isinstance(maint, dict) else {"enabled": False, "message": ""},
            registrations_open=bool(reg.get("enabled", True)) if isinstance(reg, dict) else True,
            version_policy={
                "min_version": min_v.get("version", "1.0.0") if isinstance(min_v, dict) else "1.0.0",
                "recommended_version": rec_v.get("version", "1.0.0") if isinstance(rec_v, dict) else "1.0.0",
                "force_update": bool(min_v.get("force_update", False)) if isinstance(min_v, dict) else False,
                "play_store_url": OFFICIAL_PLAY_STORE_URL,
                "release_notes": rec_v.get("release_notes", "") if isinstance(rec_v, dict) else "",
            },
            announcement=ann if isinstance(ann, dict) else {"enabled": False, "title": "", "message": "", "type": "info"},
            feature_flags=flags if isinstance(flags, dict) else {},
            default_model=ai_cfg.get("default_model", "gemini-3.8-flash") if isinstance(ai_cfg, dict) else "gemini-3.8-flash",
            available_models=active_models,
            plans=public_plans,
            support_email=OFFICIAL_SUPPORT_EMAIL,
            server_time_utc=now.isoformat(),
        )

    @classmethod
    def check_app_version_dynamic(cls, current_version: str, platform: str = "android") -> AppVersionCheckResponse:
        """Vérifie dynamiquement la version par rapport aux paramètres système actuels."""
        settings_map = cls._get_all_settings_map()
        min_v = settings_map.get("min_app_version", {"version": "1.0.0", "force_update": False})
        rec_v = settings_map.get("recommended_app_version", {"version": "1.0.0", "release_notes": "Version officielle de référence."})

        min_version_str = min_v.get("version", "1.0.0") if isinstance(min_v, dict) else "1.0.0"
        force_update_flag = bool(min_v.get("force_update", False)) if isinstance(min_v, dict) else False
        recommended_version_str = rec_v.get("version", "1.0.0") if isinstance(rec_v, dict) else "1.0.0"
        notes = rec_v.get("release_notes", "") if isinstance(rec_v, dict) else ""

        is_obsolete = _is_version_lower(current_version, min_version_str)
        is_update_available = is_obsolete or _is_version_lower(current_version, recommended_version_str)
        force_update = is_obsolete or force_update_flag

        return AppVersionCheckResponse(
            current_version=current_version,
            latest_version=recommended_version_str,
            min_supported_version=min_version_str,
            is_update_available=is_update_available,
            is_critical_update=force_update,
            play_store_url=OFFICIAL_PLAY_STORE_URL,
            is_play_store_published=True,
            release_notes=notes,
        )
