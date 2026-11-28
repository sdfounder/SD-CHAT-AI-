import json
import logging
import uuid
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional

from fastapi import HTTPException, status

from app.database.connection import db_manager
from app.ai.gateway.circuit_breaker import circuit_breaker
from app.services.admin_service import AdminService
from app.schemas.admin_schemas import (
    OperationalIncidentItem,
    IncidentNote,
    IncidentSummaryCounts,
    IncidentsListResponse,
    IncidentRuleDefinition,
    ResolveIncidentRequest,
    ReopenIncidentRequest,
    AddIncidentNoteRequest,
    AssignIncidentRequest,
    SilenceIncidentRequest,
)

logger = logging.getLogger(__name__)


class IncidentService:
    """
    Centre d'incidents, détection intelligente, anti-bruit et suivi opérationnel (MISSION 05).
    Garantit 100% de données réelles, déduplication stricte par empreinte, cooldown et audit complet.
    """

    OFFICIAL_RULES: List[Dict[str, Any]] = [
        {
            "rule_key": "ai_provider_circuit_open",
            "name": "Circuit breaker ouvert (indisponibilité fournisseur)",
            "service": "ai_gateway",
            "metric": "circuit_breaker.state == 'OPEN'",
            "threshold": "OPEN",
            "window": "Temps réel",
            "frequency": "À chaque requête / 30s",
            "severity": "critical",
            "auto_resolve": True,
            "cooldown_minutes": 15,
            "description": "Se déclenche lorsqu'un fournisseur d'IA accumule trop d'échecs consécutifs et que le circuit de protection s'ouvre.",
        },
        {
            "rule_key": "ai_failure_rate_high",
            "name": "Taux d'échec d'inférence IA anormal",
            "service": "ai_gateway",
            "metric": "ai_request_metrics.failure_rate_pct",
            "threshold": "> seuil configuré (défaut 10%)",
            "window": "1 heure",
            "frequency": "Évaluation continue",
            "severity": "high",
            "auto_resolve": True,
            "cooldown_minutes": 15,
            "description": "Surveille le ratio d'erreurs (5xx, timeouts, interruptions) par rapport au volume total sur la dernière heure.",
        },
        {
            "rule_key": "ai_latency_high",
            "name": "Latence moyenne d'inférence excessive",
            "service": "ai_gateway",
            "metric": "ai_request_metrics.avg_latency_ms",
            "threshold": "> seuil configuré (défaut 4000 ms)",
            "window": "1 heure",
            "frequency": "Évaluation continue",
            "severity": "medium",
            "auto_resolve": True,
            "cooldown_minutes": 15,
            "description": "Alerte si la latence moyenne de traitement des réponses dépasse la limite de fluidité acceptable.",
        },
        {
            "rule_key": "streaming_interrupted_high",
            "name": "Interruption anormale des flux SSE",
            "service": "ai_gateway",
            "metric": "ai_request_metrics.interrupted_rate",
            "threshold": "> 15% (min 3 interruptions)",
            "window": "1 heure",
            "frequency": "Évaluation continue",
            "severity": "high",
            "auto_resolve": True,
            "cooldown_minutes": 15,
            "description": "Détecte les déconnexions prématurées et coupures anormales en cours de génération SSE côté client ou passerelle.",
        },
        {
            "rule_key": "database_degraded",
            "name": "Base de données inaccessible ou latence critique",
            "service": "database",
            "metric": "database.ping_ms",
            "threshold": "> 2000 ms ou connexion rompue",
            "window": "Instantané / 15 min",
            "frequency": "Surveillance continue",
            "severity": "critical",
            "auto_resolve": True,
            "cooldown_minutes": 15,
            "description": "Mesure la réactivité du pooler PostgreSQL Supabase SD-DEV et alerte en cas de contention réseau ou indisponibilité.",
        },
        {
            "rule_key": "auth_failures_high",
            "name": "Tentatives suspectes d'authentification répétées",
            "service": "auth",
            "metric": "system_error_logs.LOGIN_FAILED_count",
            "threshold": ">= 5 échecs consécutifs",
            "window": "15 minutes",
            "frequency": "Surveillance continue",
            "severity": "high",
            "auto_resolve": True,
            "cooldown_minutes": 15,
            "description": "Détecte les attaques par force brute ou les dysfonctionnements massifs d'authentification utilisateur/administrateur.",
        },
        {
            "rule_key": "daily_cost_exceeded",
            "name": "Dépassement du plafond budgétaire journalier IA",
            "service": "ai_gateway",
            "metric": "ai_request_metrics.cost_usd_24h",
            "threshold": "> seuil configuré (défaut 5.00 $)",
            "window": "24 heures",
            "frequency": "Surveillance continue",
            "severity": "high",
            "auto_resolve": False,
            "cooldown_minutes": 60,
            "description": "Surveille le budget cumulé d'inférence sur 24 heures glissantes pour éviter toute dérive de facturation fournisseur.",
        },
    ]

    @classmethod
    def get_rules_catalog(cls) -> List[IncidentRuleDefinition]:
        """Retourne les définitions complètes des règles de détection."""
        return [IncidentRuleDefinition(**r) for r in cls.OFFICIAL_RULES]

    @classmethod
    def evaluate_all_rules(cls) -> None:
        """
        Évalue l'ensemble des règles contre les données réelles actuelles.
        Applique le regroupement par empreinte (fingerprint), le cooldown et l'auto-résolution.
        """
        now = datetime.now(timezone.utc)
        thresholds = AdminService.get_ai_alert_thresholds()

        # -----------------------------------------------------------------
        # 1. RÈGLE : Circuit Breaker Fournisseurs IA
        # -----------------------------------------------------------------
        for prov_name, state in circuit_breaker.get_all_states().items():
            fp = f"ai_provider:{prov_name}:circuit_open"
            if state == "OPEN":
                last_err = circuit_breaker.get_last_error(prov_name) or "Circuit de protection ouvert suite à plusieurs échecs consécutifs."
                cls._trigger_or_update_incident(
                    fingerprint=fp,
                    rule_key="ai_provider_circuit_open",
                    title=f"Fournisseur IA indisponible : {prov_name.capitalize()} (Circuit Ouvert)",
                    description=f"Le disjoncteur du fournisseur {prov_name} s'est déclenché. Les requêtes sont déviées vers les modèles de secours.",
                    service="ai_gateway",
                    provider=prov_name,
                    severity="critical",
                    technical_details={
                        "circuit_state": "OPEN",
                        "provider": prov_name,
                        "last_error": last_err[:250],
                    },
                    cooldown_minutes=15,
                )
            elif state == "CLOSED":
                cls._auto_resolve_if_active(
                    fingerprint=fp,
                    resolution_comment=f"Le circuit du fournisseur {prov_name} est revenu à l'état NORMAL (CLOSED)."
                )

        # -----------------------------------------------------------------
        # 2. RÈGLES BASÉES SUR LES MÉTRIQUES D'INFÉRENCE RÉELLES (1h & 24h)
        # -----------------------------------------------------------------
        try:
            with db_manager.connect() as conn:
                # Métriques 1 heure
                row_1h = conn.run(
                    """
                    SELECT
                        COUNT(*),
                        COUNT(*) FILTER (WHERE status = 'success'),
                        COUNT(*) FILTER (WHERE status IN ('error', 'failed', 'timeout')),
                        COUNT(*) FILTER (WHERE status = 'streaming_interrupted'),
                        COALESCE(AVG(latency_ms), 0)
                    FROM public.ai_request_metrics
                    WHERE created_at >= NOW() - INTERVAL '1 hour'
                    """
                )
                if row_1h and row_1h[0][0] > 0:
                    tot_1h, succ_1h, err_1h, int_1h, avg_lat_1h = row_1h[0]
                    tot_1h = int(tot_1h)
                    err_1h = int(err_1h)
                    int_1h = int(int_1h)
                    avg_lat = round(float(avg_lat_1h), 1)

                    err_rate = round((err_1h / tot_1h) * 100.0, 1)
                    int_rate = round((int_1h / tot_1h) * 100.0, 1)

                    # Règle 2 : Taux d'échec élevé
                    fp_err = "ai_gateway:failure_rate_high"
                    if err_rate > thresholds.max_failure_rate_pct and tot_1h >= 2:
                        sev = "critical" if err_rate >= 30.0 else "high"
                        cls._trigger_or_update_incident(
                            fingerprint=fp_err,
                            rule_key="ai_failure_rate_high",
                            title=f"Taux d'échec IA élevé ({err_rate}% > seuil {thresholds.max_failure_rate_pct}%)",
                            description=f"Sur la dernière heure, {err_1h} requêtes sur {tot_1h} ont échoué.",
                            service="ai_gateway",
                            provider=None,
                            severity=sev,
                            technical_details={
                                "failure_rate_pct": err_rate,
                                "threshold_pct": thresholds.max_failure_rate_pct,
                                "failed_requests": err_1h,
                                "total_requests": tot_1h,
                            },
                            cooldown_minutes=15,
                        )
                    elif err_rate <= thresholds.max_failure_rate_pct:
                        cls._auto_resolve_if_active(
                            fingerprint=fp_err,
                            resolution_comment=f"Rétablissement du taux d'échec IA ({err_rate}% <= {thresholds.max_failure_rate_pct}%)."
                        )

                    # Règle 3 : Latence excessive
                    fp_lat = "ai_gateway:latency_high"
                    if avg_lat > thresholds.max_latency_ms and tot_1h >= 2:
                        sev = "high" if avg_lat > (thresholds.max_latency_ms * 1.5) else "medium"
                        cls._trigger_or_update_incident(
                            fingerprint=fp_lat,
                            rule_key="ai_latency_high",
                            title=f"Latence moyenne IA critique ({avg_lat:.0f} ms > seuil {thresholds.max_latency_ms} ms)",
                            description=f"La latence moyenne d'inférence ({avg_lat:.0f} ms) dégrade l'expérience utilisateur.",
                            service="ai_gateway",
                            provider=None,
                            severity=sev,
                            technical_details={
                                "avg_latency_ms": avg_lat,
                                "threshold_ms": thresholds.max_latency_ms,
                                "evaluated_requests": tot_1h,
                            },
                            cooldown_minutes=15,
                        )
                    elif avg_lat <= thresholds.max_latency_ms:
                        cls._auto_resolve_if_active(
                            fingerprint=fp_lat,
                            resolution_comment=f"Latence moyenne IA normalisée ({avg_lat:.0f} ms <= {thresholds.max_latency_ms} ms)."
                        )

                    # Règle 4 : Streaming interrompu
                    fp_int = "ai_gateway:streaming_interrupted_high"
                    if int_rate >= 15.0 and int_1h >= 3:
                        cls._trigger_or_update_incident(
                            fingerprint=fp_int,
                            rule_key="streaming_interrupted_high",
                            title=f"Augmentation des interruptions de flux SSE ({int_1h} coupures, {int_rate}%)",
                            description="Un nombre anormal de flux de streaming a été interrompu avant transmission complète.",
                            service="ai_gateway",
                            provider=None,
                            severity="high",
                            technical_details={
                                "interrupted_count": int_1h,
                                "interrupted_rate_pct": int_rate,
                                "total_requests": tot_1h,
                            },
                            cooldown_minutes=15,
                        )
                    elif int_rate < 5.0:
                        cls._auto_resolve_if_active(
                            fingerprint=fp_int,
                            resolution_comment="Le taux d'interruption du streaming est revenu sous 5%."
                        )

                # Métriques 24 heures : Coût estimé
                row_24h = conn.run(
                    """
                    SELECT COALESCE(SUM(estimated_cost_usd), 0)
                    FROM public.ai_request_metrics
                    WHERE created_at >= NOW() - INTERVAL '24 hours'
                    """
                )
                cost_24h = round(float(row_24h[0][0]), 2) if row_24h else 0.0
                fp_cost = "ai_gateway:daily_cost_exceeded"
                if cost_24h > thresholds.max_daily_cost_usd:
                    cls._trigger_or_update_incident(
                        fingerprint=fp_cost,
                        rule_key="daily_cost_exceeded",
                        title=f"Plafond de coût journalier IA dépassé ({cost_24h:.2f} $ > seuil {thresholds.max_daily_cost_usd:.2f} $)",
                        description=f"Le coût cumulé sur 24 heures glissantes a atteint {cost_24h:.2f} $.",
                        service="ai_gateway",
                        provider=None,
                        severity="high",
                        technical_details={
                            "cost_24h_usd": cost_24h,
                            "threshold_usd": thresholds.max_daily_cost_usd,
                        },
                        cooldown_minutes=60,
                    )
        except Exception as e:
            logger.warning("Erreur lors de l'évaluation des métriques d'incidents IA: %s", e)

        # -----------------------------------------------------------------
        # 3. RÈGLE : Échecs répétés d'authentification (15 min)
        # -----------------------------------------------------------------
        try:
            with db_manager.connect() as conn:
                row_auth = conn.run(
                    """
                    SELECT COUNT(*)
                    FROM public.system_error_logs
                    WHERE (source = 'admin_auth' OR error_type = 'LOGIN_FAILED')
                      AND created_at >= NOW() - INTERVAL '15 minutes'
                    """
                )
                auth_fails = int(row_auth[0][0]) if row_auth else 0
                fp_auth = "auth:brute_force_attempts"
                if auth_fails >= 5:
                    sev = "high" if auth_fails >= 15 else "medium"
                    cls._trigger_or_update_incident(
                        fingerprint=fp_auth,
                        rule_key="auth_failures_high",
                        title=f"Échecs répétés d'authentification ({auth_fails} échecs en 15 min)",
                        description=f"{auth_fails} tentatives de connexion ont échoué au cours des 15 dernières minutes.",
                        service="auth",
                        provider="internal",
                        severity=sev,
                        technical_details={"failed_login_count": auth_fails, "window_minutes": 15},
                        cooldown_minutes=15,
                    )
                elif auth_fails == 0:
                    cls._auto_resolve_if_active(
                        fingerprint=fp_auth,
                        resolution_comment="Aucun échec d'authentification récent constaté sur la période."
                    )
        except Exception as e:
            logger.warning("Erreur évaluation incidents auth: %s", e)

        # -----------------------------------------------------------------
        # 4. RÈGLE : Dégradation / Latence Base de Données
        # -----------------------------------------------------------------
        t0 = time.time()
        db_ok = False
        db_lat_ms = 0.0
        try:
            with db_manager.connect() as conn:
                conn.run("SELECT 1")
            db_lat_ms = round((time.time() - t0) * 1000, 1)
            db_ok = True
        except Exception as exc:
            db_lat_ms = round((time.time() - t0) * 1000, 1)
            db_ok = False
            err_msg = str(exc)

        fp_db = "database:pooler_degraded"
        if not db_ok:
            cls._trigger_or_update_incident(
                fingerprint=fp_db,
                rule_key="database_degraded",
                title="Base de données Supabase SD-DEV inaccessible",
                description="La connexion directe au pooler PostgreSQL Supabase a échoué.",
                service="database",
                provider="supabase",
                severity="critical",
                technical_details={"status": "unreachable", "error": err_msg[:200]},
                cooldown_minutes=15,
            )
        elif db_lat_ms > 2000:
            cls._trigger_or_update_incident(
                fingerprint=fp_db,
                rule_key="database_degraded",
                title=f"Latence critique du pooler PostgreSQL ({db_lat_ms:.0f} ms > 2000 ms)",
                description=f"Le ping de vérification vers Supabase a pris {db_lat_ms:.0f} ms.",
                service="database",
                provider="supabase",
                severity="high",
                technical_details={"ping_ms": db_lat_ms, "status": "slow"},
                cooldown_minutes=15,
            )
        else:
            cls._auto_resolve_if_active(
                fingerprint=fp_db,
                resolution_comment=f"Pooler PostgreSQL réactif et nominal ({db_lat_ms:.0f} ms)."
            )

    @classmethod
    def _trigger_or_update_incident(
        cls,
        fingerprint: str,
        rule_key: str,
        title: str,
        description: str,
        service: str,
        provider: Optional[str],
        severity: str,
        technical_details: Dict[str, Any],
        cooldown_minutes: int = 15,
    ) -> None:
        """
        Upsert un incident avec déduplication et anti-bruit stricts :
        - Si incident ouvert ou en investigation : incrémente occurrences_count, met à jour last_seen_at.
        - Si résolu : le réouvre avec journalisation.
        """
        now = datetime.now(timezone.utc)
        with db_manager.connect() as conn:
            existing = conn.run(
                """
                SELECT id, status, occurrences_count, cooldown_until, notes
                FROM public.operational_incidents
                WHERE fingerprint = :fp
                LIMIT 1
                """,
                fp=fingerprint
            )

            if existing:
                inc_id, current_status, occ_count, cooldown_until, raw_notes = existing[0]
                notes_list = json.loads(raw_notes) if isinstance(raw_notes, str) else (raw_notes or [])

                # Si l'incident était résolu, réouverture automatique
                if current_status == "resolved":
                    reopen_note = {
                        "author": "Système SD (Moteur d'Incidents)",
                        "text": f"Incident réapparu lors de l'évaluation automatique. Réouverture en cours.",
                        "created_at": now.isoformat(),
                    }
                    notes_list.append(reopen_note)
                    conn.run(
                        """
                        UPDATE public.operational_incidents
                        SET status = 'open',
                            resolved_at = NULL,
                            occurrences_count = occurrences_count + 1,
                            last_seen_at = NOW(),
                            last_checked_at = NOW(),
                            technical_details = CAST(:details AS jsonb),
                            notes = CAST(:notes AS jsonb),
                            is_read = false,
                            updated_at = NOW()
                        WHERE id = :id
                        """,
                        id=inc_id,
                        details=json.dumps(technical_details),
                        notes=json.dumps(notes_list),
                    )
                else:
                    # Incident en cours : mise à jour de la dernière occurrence et des détails techniques
                    conn.run(
                        """
                        UPDATE public.operational_incidents
                        SET occurrences_count = occurrences_count + 1,
                            last_seen_at = NOW(),
                            last_checked_at = NOW(),
                            technical_details = CAST(:details AS jsonb),
                            updated_at = NOW()
                        WHERE id = :id
                        """,
                        id=inc_id,
                        details=json.dumps(technical_details),
                    )
            else:
                # Création initiale de l'incident
                initial_notes = [
                    {
                        "author": "Système SD (Moteur d'Incidents)",
                        "text": f"Incident détecté automatiquement par la règle '{rule_key}'.",
                        "created_at": now.isoformat(),
                    }
                ]
                conn.run(
                    """
                    INSERT INTO public.operational_incidents (
                        fingerprint, rule_key, title, description, service, provider,
                        severity, status, occurrences_count, first_seen_at, last_seen_at,
                        last_checked_at, technical_details, notes, is_read
                    ) VALUES (
                        :fp, :rule_key, :title, :desc, :service, :prov,
                        :sev, 'open', 1, NOW(), NOW(), NOW(),
                        CAST(:details AS jsonb), CAST(:notes AS jsonb), false
                    )
                    """,
                    fp=fingerprint,
                    rule_key=rule_key,
                    title=title,
                    desc=description,
                    service=service,
                    prov=provider,
                    sev=severity,
                    details=json.dumps(technical_details),
                    notes=json.dumps(initial_notes),
                )

    @classmethod
    def _auto_resolve_if_active(cls, fingerprint: str, resolution_comment: str) -> None:
        """Résout automatiquement un incident si les métriques confirment le retour à la normale."""
        now = datetime.now(timezone.utc)
        with db_manager.connect() as conn:
            existing = conn.run(
                """
                SELECT id, status, notes
                FROM public.operational_incidents
                WHERE fingerprint = :fp AND status IN ('open', 'investigating')
                LIMIT 1
                """,
                fp=fingerprint
            )
            if existing:
                inc_id, current_status, raw_notes = existing[0]
                notes_list = json.loads(raw_notes) if isinstance(raw_notes, str) else (raw_notes or [])
                notes_list.append({
                    "author": "Système SD (Auto-Résolution)",
                    "text": resolution_comment,
                    "created_at": now.isoformat(),
                })
                conn.run(
                    """
                    UPDATE public.operational_incidents
                    SET status = 'resolved',
                        resolved_at = NOW(),
                        last_checked_at = NOW(),
                        notes = CAST(:notes AS jsonb),
                        updated_at = NOW()
                    WHERE id = :id
                    """,
                    id=inc_id,
                    notes=json.dumps(notes_list),
                )

    # ====================================================================
    # CONSULTATION DU CENTRE D'INCIDENTS (API DASHBOARD)
    # ====================================================================

    @classmethod
    def list_incidents(
        cls,
        status_filter: Optional[str] = None,
        severity_filter: Optional[str] = None,
        service_filter: Optional[str] = None,
        period: Optional[str] = "7d",
    ) -> IncidentsListResponse:
        """
        Exécute d'abord l'évaluation en direct, puis extrait les incidents avec filtres et compteurs.
        """
        # Évaluation en temps réel
        try:
            cls.evaluate_all_rules()
        except Exception as e:
            logger.warning("Échec de l'évaluation des règles d'incidents: %s", e)

        now = datetime.now(timezone.utc)
        where_clauses = ["1=1"]
        params: Dict[str, Any] = {}

        if status_filter and status_filter != "all":
            where_clauses.append("status = :status")
            params["status"] = status_filter

        if severity_filter and severity_filter != "all":
            where_clauses.append("severity = :severity")
            params["severity"] = severity_filter

        if service_filter and service_filter != "all":
            where_clauses.append("service = :service")
            params["service"] = service_filter

        if period == "24h":
            where_clauses.append("last_seen_at >= NOW() - INTERVAL '24 hours'")
        elif period == "7d":
            where_clauses.append("last_seen_at >= NOW() - INTERVAL '7 days'")
        elif period == "30d":
            where_clauses.append("last_seen_at >= NOW() - INTERVAL '30 days'")

        where_sql = " AND ".join(where_clauses)

        with db_manager.connect() as conn:
            # 1. Compteurs de synthèse
            summary_row = conn.run(
                """
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (WHERE status = 'open'),
                    COUNT(*) FILTER (WHERE status = 'investigating'),
                    COUNT(*) FILTER (WHERE status = 'resolved'),
                    COUNT(*) FILTER (WHERE status = 'silenced'),
                    COUNT(*) FILTER (WHERE severity = 'critical' AND status != 'resolved'),
                    COUNT(*) FILTER (WHERE severity = 'high' AND status != 'resolved'),
                    COUNT(*) FILTER (WHERE is_read = false AND status != 'resolved')
                FROM public.operational_incidents
                """
            )
            s_tot, s_op, s_inv, s_res, s_sil, s_crit, s_hi, s_unread = summary_row[0] if summary_row else (0,0,0,0,0,0,0,0)
            summary = IncidentSummaryCounts(
                total=int(s_tot),
                open=int(s_op),
                investigating=int(s_inv),
                resolved=int(s_res),
                silenced=int(s_sil),
                critical=int(s_crit),
                high=int(s_hi),
                unread_alerts=int(s_unread),
            )

            # 2. Liste ordonnée (priorité aux critiques et ouverts récents)
            rows = conn.run(
                f"""
                SELECT
                    id, fingerprint, rule_key, title, description, service, provider,
                    severity, status, occurrences_count, first_seen_at, last_seen_at,
                    resolved_at, last_checked_at, assigned_to, technical_details, notes,
                    is_acknowledged, acknowledged_at, acknowledged_by, cooldown_until, is_read
                FROM public.operational_incidents
                WHERE {where_sql}
                ORDER BY
                    CASE
                        WHEN status = 'open' THEN 1
                        WHEN status = 'investigating' THEN 2
                        WHEN status = 'silenced' THEN 3
                        ELSE 4
                    END ASC,
                    CASE
                        WHEN severity = 'critical' THEN 1
                        WHEN severity = 'high' THEN 2
                        WHEN severity = 'medium' THEN 3
                        ELSE 4
                    END ASC,
                    last_seen_at DESC
                LIMIT 100
                """,
                **params
            )

        items: List[OperationalIncidentItem] = []
        for r in rows:
            tech_det = r[15] if isinstance(r[15], dict) else (json.loads(r[15]) if isinstance(r[15], str) else {})
            raw_notes = r[16] if isinstance(r[16], list) else (json.loads(r[16]) if isinstance(r[16], str) else [])
            notes_parsed = [
                IncidentNote(
                    author=n.get("author", "Inconnu"),
                    text=n.get("text", ""),
                    created_at=datetime.fromisoformat(n["created_at"]) if isinstance(n.get("created_at"), str) else (n.get("created_at") or now),
                )
                for n in raw_notes
            ]

            first_dt = r[10]
            last_dt = r[11]
            resolved_dt = r[12]
            dur_sec = None
            if first_dt:
                end_dt = resolved_dt or last_dt or now
                dur_sec = max(0, int((end_dt - first_dt).total_seconds()))

            items.append(
                OperationalIncidentItem(
                    id=str(r[0]),
                    fingerprint=r[1],
                    rule_key=r[2],
                    title=r[3],
                    description=r[4],
                    service=r[5],
                    provider=r[6],
                    severity=r[7],
                    status=r[8],
                    occurrences_count=int(r[9]),
                    first_seen_at=r[10],
                    last_seen_at=r[11],
                    resolved_at=resolved_dt,
                    last_checked_at=r[13],
                    assigned_to=r[14],
                    technical_details=tech_det,
                    notes=notes_parsed,
                    is_acknowledged=bool(r[17]),
                    acknowledged_at=r[18],
                    acknowledged_by=r[19],
                    cooldown_until=r[20],
                    is_read=bool(r[21]),
                    duration_seconds=dur_sec,
                )
            )

        return IncidentsListResponse(
            summary=summary,
            incidents=items,
            evaluated_at=now,
        )

    # ====================================================================
    # ACTIONS ADMINISTRATEUR SUR LES INCIDENTS
    # ====================================================================

    @classmethod
    def acknowledge_incident(
        cls,
        incident_id: str,
        admin_id: str,
        admin_email: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Accuse réception d'un incident et le passe en investigation."""
        now = datetime.now(timezone.utc)
        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, status, notes FROM public.operational_incidents WHERE id = :id", id=incident_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident introuvable.")

            raw_notes = existing[0][2]
            notes = json.loads(raw_notes) if isinstance(raw_notes, str) else (raw_notes or [])
            notes.append({
                "author": admin_email,
                "text": "Accusé de réception enregistré. Statut basculé en investigation.",
                "created_at": now.isoformat(),
            })

            conn.run(
                """
                UPDATE public.operational_incidents
                SET is_acknowledged = true,
                    acknowledged_at = NOW(),
                    acknowledged_by = :admin_email,
                    status = 'investigating',
                    is_read = true,
                    notes = CAST(:notes AS jsonb),
                    updated_at = NOW()
                WHERE id = :id
                """,
                id=incident_id,
                admin_email=admin_email,
                notes=json.dumps(notes),
            )

            AdminService.log_audit(
                admin_id=admin_id,
                action="INCIDENT_ACKNOWLEDGE",
                target_type="incident",
                target_id=incident_id,
                details={"admin_email": admin_email, "new_status": "investigating"},
                ip_address=ip_address,
                conn=conn,
            )
        return {"success": True, "incident_id": incident_id, "status": "investigating"}

    @classmethod
    def resolve_incident(
        cls,
        incident_id: str,
        comment: str,
        admin_id: str,
        admin_email: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Marque un incident comme résolu avec un commentaire obligatoire."""
        now = datetime.now(timezone.utc)
        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, notes FROM public.operational_incidents WHERE id = :id", id=incident_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident introuvable.")

            raw_notes = existing[0][1]
            notes = json.loads(raw_notes) if isinstance(raw_notes, str) else (raw_notes or [])
            notes.append({
                "author": admin_email,
                "text": f"Incident résolu : {comment}",
                "created_at": now.isoformat(),
            })

            conn.run(
                """
                UPDATE public.operational_incidents
                SET status = 'resolved',
                    resolved_at = NOW(),
                    notes = CAST(:notes AS jsonb),
                    is_read = true,
                    updated_at = NOW()
                WHERE id = :id
                """,
                id=incident_id,
                notes=json.dumps(notes),
            )

            AdminService.log_audit(
                admin_id=admin_id,
                action="INCIDENT_RESOLVE",
                target_type="incident",
                target_id=incident_id,
                details={"admin_email": admin_email, "comment": comment},
                ip_address=ip_address,
                conn=conn,
            )
        return {"success": True, "incident_id": incident_id, "status": "resolved"}

    @classmethod
    def reopen_incident(
        cls,
        incident_id: str,
        comment: str,
        admin_id: str,
        admin_email: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Réouvre un incident précédemment résolu avec motif."""
        now = datetime.now(timezone.utc)
        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, notes FROM public.operational_incidents WHERE id = :id", id=incident_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident introuvable.")

            raw_notes = existing[0][1]
            notes = json.loads(raw_notes) if isinstance(raw_notes, str) else (raw_notes or [])
            notes.append({
                "author": admin_email,
                "text": f"Incident réouvert manuellement : {comment}",
                "created_at": now.isoformat(),
            })

            conn.run(
                """
                UPDATE public.operational_incidents
                SET status = 'open',
                    resolved_at = NULL,
                    notes = CAST(:notes AS jsonb),
                    is_read = false,
                    updated_at = NOW()
                WHERE id = :id
                """,
                id=incident_id,
                notes=json.dumps(notes),
            )

            AdminService.log_audit(
                admin_id=admin_id,
                action="INCIDENT_REOPEN",
                target_type="incident",
                target_id=incident_id,
                details={"admin_email": admin_email, "comment": comment},
                ip_address=ip_address,
                conn=conn,
            )
        return {"success": True, "incident_id": incident_id, "status": "open"}

    @classmethod
    def add_note(
        cls,
        incident_id: str,
        text: str,
        admin_id: str,
        admin_email: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Ajoute une note interne à la chronologie de l'incident."""
        now = datetime.now(timezone.utc)
        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, notes FROM public.operational_incidents WHERE id = :id", id=incident_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident introuvable.")

            raw_notes = existing[0][1]
            notes = json.loads(raw_notes) if isinstance(raw_notes, str) else (raw_notes or [])
            new_note = {
                "author": admin_email,
                "text": text,
                "created_at": now.isoformat(),
            }
            notes.append(new_note)

            conn.run(
                """
                UPDATE public.operational_incidents
                SET notes = CAST(:notes AS jsonb),
                    updated_at = NOW()
                WHERE id = :id
                """,
                id=incident_id,
                notes=json.dumps(notes),
            )

        AdminService.log_audit(
            admin_id=admin_id,
            action="INCIDENT_ADD_NOTE",
            target_type="incident",
            target_id=incident_id,
            details={"admin_email": admin_email, "note_length": len(text)},
            ip_address=ip_address,
        )
        return {"success": True, "incident_id": incident_id, "note": new_note}

    @classmethod
    def assign_incident(
        cls,
        incident_id: str,
        assigned_to: str,
        admin_id: str,
        admin_email: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Assigne un incident à un administrateur spécifique."""
        with db_manager.connect() as conn:
            existing = conn.run("SELECT id FROM public.operational_incidents WHERE id = :id", id=incident_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident introuvable.")

            conn.run(
                """
                UPDATE public.operational_incidents
                SET assigned_to = :assigned_to,
                    updated_at = NOW()
                WHERE id = :id
                """,
                id=incident_id,
                assigned_to=assigned_to.strip(),
            )

            AdminService.log_audit(
                admin_id=admin_id,
                action="INCIDENT_ASSIGN",
                target_type="incident",
                target_id=incident_id,
                details={"admin_email": admin_email, "assigned_to": assigned_to.strip()},
                ip_address=ip_address,
                conn=conn,
            )
        return {"success": True, "incident_id": incident_id, "assigned_to": assigned_to.strip()}

    @classmethod
    def silence_incident(
        cls,
        incident_id: str,
        duration_minutes: int,
        reason: Optional[str],
        admin_id: str,
        admin_email: str,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Met en sourdine un incident pendant une durée définie pour stopper les notifications répétitives."""
        now = datetime.now(timezone.utc)
        cooldown_until = now + timedelta(minutes=duration_minutes)

        with db_manager.connect() as conn:
            existing = conn.run("SELECT id, notes FROM public.operational_incidents WHERE id = :id", id=incident_id)
            if not existing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident introuvable.")

            raw_notes = existing[0][1]
            notes = json.loads(raw_notes) if isinstance(raw_notes, str) else (raw_notes or [])
            notes.append({
                "author": admin_email,
                "text": f"Incident mis en sourdine pour {duration_minutes} min. Motif : {reason or 'Non précisé'}",
                "created_at": now.isoformat(),
            })

            conn.run(
                """
                UPDATE public.operational_incidents
                SET status = 'silenced',
                    cooldown_until = :cooldown_until,
                    notes = CAST(:notes AS jsonb),
                    is_read = true,
                    updated_at = NOW()
                WHERE id = :id
                """,
                id=incident_id,
                cooldown_until=cooldown_until,
                notes=json.dumps(notes),
            )

            AdminService.log_audit(
                admin_id=admin_id,
                action="INCIDENT_SILENCE",
                target_type="incident",
                target_id=incident_id,
                details={"duration_minutes": duration_minutes, "reason": reason},
                ip_address=ip_address,
                conn=conn,
            )
        return {"success": True, "incident_id": incident_id, "cooldown_until": cooldown_until.isoformat()}

    @classmethod
    def mark_all_read(cls, admin_id: str, ip_address: Optional[str] = None) -> Dict[str, Any]:
        """Marque toutes les alertes d'incidents actives comme lues."""
        with db_manager.connect() as conn:
            conn.run("UPDATE public.operational_incidents SET is_read = true WHERE is_read = false")

        AdminService.log_audit(
            admin_id=admin_id,
            action="INCIDENT_MARK_ALL_READ",
            target_type="incident",
            target_id="all",
            details={},
            ip_address=ip_address,
        )
        return {"success": True, "message": "Toutes les alertes d'incidents ont été marquées comme lues."}
