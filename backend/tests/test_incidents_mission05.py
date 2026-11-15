import uuid
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import db_manager
from app.core.security import create_admin_access_token
from app.services.incident_service import IncidentService

client = TestClient(app)


def test_incidents_security_unauthenticated_and_forbidden():
    """
    Vérifie le contrôle d'accès strict sur le centre d'incidents :
    - Non authentifié -> HTTP 401
    - Utilisateur standard (non admin) -> HTTP 403
    """
    # 1. Non authentifié
    resp_unauth = client.get("/api/v1/admin/incidents")
    assert resp_unauth.status_code == 401

    # 2. Utilisateur standard
    test_uid = f"user-incidents-{uuid.uuid4().hex[:8]}"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, role) VALUES (:id, :email, 'user') ON CONFLICT (id) DO NOTHING",
            id=test_uid,
            email=f"{test_uid}@sd-chat.ai",
        )
    user_headers = {"Authorization": f"Bearer dev-token-{test_uid}"}

    resp_forbidden = client.get("/api/v1/admin/incidents", headers=user_headers)
    assert resp_forbidden.status_code == 403
    assert "administrateur" in resp_forbidden.json()["detail"].lower()

    # Nettoyage
    with db_manager.connect() as conn:
        conn.run("DELETE FROM public.profiles WHERE id = :id", id=test_uid)


def test_incident_rules_catalog():
    """
    Vérifie la présence et la complétude des 7 règles d'incident officielles.
    """
    admin_token = create_admin_access_token("a16a6379-d44a-4f02-9183-99fa6de9d4a7", "sekoudiaby433@gmail.com")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    resp = client.get("/api/v1/admin/incidents/rules", headers=admin_headers)
    assert resp.status_code == 200
    rules = resp.json()
    assert len(rules) >= 7

    rule_keys = [r["rule_key"] for r in rules]
    expected_rules = [
        "ai_provider_circuit_open",
        "ai_failure_rate_high",
        "ai_latency_high",
        "streaming_interrupted_high",
        "database_degraded",
        "auth_failures_high",
        "daily_cost_exceeded",
    ]
    for er in expected_rules:
        assert er in rule_keys


def test_incident_detection_deduplication_and_lifecycle():
    """
    Vérifie le cycle complet d'un incident opérationnel :
    - Détection et création initiale
    - Déduplication stricte (anti-bruit : pas de doublon, incrémentation du compteur)
    - Accusé de réception (Acknowledge)
    - Ajout de note interne
    - Assignation
    - Mise en sourdine (Silence)
    - Résolution manuelle avec motif
    - Réouverture
    - Traçabilité complète dans le journal d'audit
    """
    admin_token = create_admin_access_token("a16a6379-d44a-4f02-9183-99fa6de9d4a7", "sekoudiaby433@gmail.com")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    test_fp = f"test:custom_engine:{uuid.uuid4().hex[:8]}"

    try:
        # 1. Déclenchement initial
        IncidentService._trigger_or_update_incident(
            fingerprint=test_fp,
            rule_key="ai_failure_rate_high",
            title="Test Échec IA Synthétique",
            description="Incident de test unitaire pour vérification anti-bruit",
            service="ai_gateway",
            provider="test_prov",
            severity="high",
            technical_details={"test": True, "metric_val": 42.0},
            cooldown_minutes=15,
        )

        # Récupération via l'API GET /admin/incidents
        resp_list = client.get("/api/v1/admin/incidents?period=24h", headers=admin_headers)
        assert resp_list.status_code == 200
        data = resp_list.json()
        assert "summary" in data
        assert "incidents" in data

        inc = next((i for i in data["incidents"] if i["fingerprint"] == test_fp), None)
        assert inc is not None
        incident_id = inc["id"]
        assert inc["status"] == "open"
        assert inc["occurrences_count"] == 1
        assert inc["severity"] == "high"

        # 2. Déduplication : second déclenchement de la même empreinte
        IncidentService._trigger_or_update_incident(
            fingerprint=test_fp,
            rule_key="ai_failure_rate_high",
            title="Test Échec IA Synthétique Répété",
            description="Deuxième occurrence",
            service="ai_gateway",
            provider="test_prov",
            severity="high",
            technical_details={"test": True, "metric_val": 48.0},
            cooldown_minutes=15,
        )

        resp_list2 = client.get("/api/v1/admin/incidents?period=24h", headers=admin_headers)
        inc2 = next(i for i in resp_list2.json()["incidents"] if i["fingerprint"] == test_fp)
        # Ne doit PAS avoir créé un deuxième incident : occurrences_count doit valoir 2
        assert inc2["id"] == incident_id
        assert inc2["occurrences_count"] == 2

        # 3. Accusé de réception (Acknowledge)
        resp_ack = client.post(f"/api/v1/admin/incidents/{incident_id}/acknowledge", headers=admin_headers)
        assert resp_ack.status_code == 200
        assert resp_ack.json()["status"] == "investigating"

        # 4. Ajout de note interne
        resp_note = client.post(
            f"/api/v1/admin/incidents/{incident_id}/note",
            json={"text": "Investigation en cours : redémarrage du worker test"},
            headers=admin_headers
        )
        assert resp_note.status_code == 200
        assert resp_note.json()["note"]["text"] == "Investigation en cours : redémarrage du worker test"

        # 5. Assignation
        resp_assign = client.post(
            f"/api/v1/admin/incidents/{incident_id}/assign",
            json={"assigned_to": "sekoudiaby433@gmail.com"},
            headers=admin_headers
        )
        assert resp_assign.status_code == 200
        assert resp_assign.json()["assigned_to"] == "sekoudiaby433@gmail.com"

        # 6. Sourdine (Silence)
        resp_silence = client.post(
            f"/api/v1/admin/incidents/{incident_id}/silence",
            json={"duration_minutes": 30, "reason": "Maintenance planifiée"},
            headers=admin_headers
        )
        assert resp_silence.status_code == 200

        # 7. Résolution manuelle
        resp_res = client.post(
            f"/api/v1/admin/incidents/{incident_id}/resolve",
            json={"comment": "Correctif appliqué, métriques revenues à la normale"},
            headers=admin_headers
        )
        assert resp_res.status_code == 200
        assert resp_res.json()["status"] == "resolved"

        # 8. Réouverture
        resp_reopen = client.post(
            f"/api/v1/admin/incidents/{incident_id}/reopen",
            json={"comment": "Le problème est réapparu après 5 minutes"},
            headers=admin_headers
        )
        assert resp_reopen.status_code == 200
        assert resp_reopen.json()["status"] == "open"

        # 9. Marquage de toutes les alertes comme lues
        resp_mark = client.post("/api/v1/admin/incidents/mark-all-read", headers=admin_headers)
        assert resp_mark.status_code == 200

        # 10. Vérification de la journalisation d'audit
        with db_manager.connect() as conn:
            audit_rows = conn.run(
                """
                SELECT action, target_type, target_id
                FROM public.admin_audit_logs
                WHERE target_id = :inc_id
                ORDER BY created_at DESC
                """,
                inc_id=incident_id
            )
            actions_logged = [r[0] for r in audit_rows]
            assert "INCIDENT_ACKNOWLEDGE" in actions_logged
            assert "INCIDENT_ADD_NOTE" in actions_logged
            assert "INCIDENT_ASSIGN" in actions_logged
            assert "INCIDENT_SILENCE" in actions_logged
            assert "INCIDENT_RESOLVE" in actions_logged
            assert "INCIDENT_REOPEN" in actions_logged

    finally:
        # Nettoyage rigoureux de l'incident de test
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.operational_incidents WHERE fingerprint = :fp", fp=test_fp)
