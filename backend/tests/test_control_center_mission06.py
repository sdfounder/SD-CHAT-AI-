import uuid
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import db_manager
from app.core.security import create_admin_access_token

client = TestClient(app)


def test_public_remote_config_endpoint_no_secrets():
    """
    Vérifie que l'endpoint public /api/v1/app/config est accessible sans authentification
    et qu'AUCUN secret, clé API ou tarif interne n'est exposé.
    """
    resp = client.get("/api/v1/app/config")
    assert resp.status_code == 200
    data = resp.json()

    # 1. Structure obligatoire
    assert data["app_name"] == "SD CHAT AI"
    assert "maintenance_mode" in data
    assert "registrations_open" in data
    assert "version_policy" in data
    assert "feature_flags" in data
    assert "default_model" in data
    assert "available_models" in data
    assert "plans" in data

    # 2. Vérification d'absence de secrets dans les modèles disponibles
    for m in data["available_models"]:
        assert "api_key" not in m
        assert "cost_input_per_million" not in m
        assert "cost_output_per_million" not in m
        assert "secret" not in m

    # 3. Vérification des plans
    for p in data["plans"]:
        assert "stripe_secret_key" not in p
        assert "secret" not in p


def test_public_dynamic_version_check():
    """
    Vérifie que /api/v1/app/version-check compare dynamiquement la version transmise
    par rapport aux règles configurées dans system_settings.
    """
    resp = client.get("/api/v1/app/version-check?current_version=0.9.0")
    assert resp.status_code == 200
    data = resp.json()
    assert data["current_version"] == "0.9.0"
    assert "latest_version" in data
    assert "min_supported_version" in data
    assert data["is_update_available"] is True


def test_control_center_security_and_permissions():
    """
    Vérifie le contrôle d'accès strict sur le Centre de Contrôle :
    - Non authentifié -> HTTP 401
    - Utilisateur standard (non admin) -> HTTP 403
    """
    # 1. Non authentifié
    assert client.get("/api/v1/admin/control-center").status_code == 401
    assert client.put("/api/v1/admin/control-center/application", json={}).status_code == 401
    assert client.put("/api/v1/admin/control-center/features", json={"flags": {}}).status_code == 401
    assert client.put("/api/v1/admin/control-center/ai-gateway", json={}).status_code == 401

    # 2. Utilisateur standard non admin
    test_uid = f"user-cc-{uuid.uuid4().hex[:8]}"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, role) VALUES (:id, :email, 'user') ON CONFLICT (id) DO NOTHING",
            id=test_uid,
            email=f"{test_uid}@sd-chat.ai",
        )
    user_headers = {"Authorization": f"Bearer dev-token-{test_uid}"}

    resp_forbidden = client.get("/api/v1/admin/control-center", headers=user_headers)
    assert resp_forbidden.status_code == 403
    assert "administrateur" in resp_forbidden.json()["detail"].lower()

    # Nettoyage
    with db_manager.connect() as conn:
        conn.run("DELETE FROM public.profiles WHERE id = :id", id=test_uid)


def test_control_center_application_update_and_audit():
    """
    Vérifie la mise à jour des paramètres applicatifs (maintenance, versions, annonce)
    avec validation SemVer et journalisation d'audit complète.
    """
    admin_token = create_admin_access_token("a16a6379-d44a-4f02-9183-99fa6de9d4a7", "sekoudiaby433@gmail.com")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Rejet d'un format SemVer invalide (HTTP 422)
    resp_invalid_semver = client.put(
        "/api/v1/admin/control-center/application",
        json={"min_version": "version-invalide-sans-chiffres"},
        headers=admin_headers,
    )
    assert resp_invalid_semver.status_code == 422

    # 2. Mise à jour valide avec commentaire
    test_comment = "Test Mission 06 : bascule temporaire et versioning"
    payload = {
        "maintenance_enabled": True,
        "maintenance_message": "Maintenance planifiée test unitaire SD",
        "registrations_open": True,
        "min_version": "1.0.1",
        "recommended_version": "1.1.0",
        "force_update": False,
        "release_notes": "Correctifs de sécurité et nouvelle passerelle",
        "announcement_enabled": True,
        "announcement_title": "Bienvenue sur SD CHAT AI",
        "announcement_message": "Message diffusé en direct sur mobile",
        "announcement_type": "info",
        "comment": test_comment,
    }
    resp_update = client.put("/api/v1/admin/control-center/application", json=payload, headers=admin_headers)
    assert resp_update.status_code == 200
    assert "maintenance_mode" in resp_update.json()["modified_keys"]

    # 3. Vérification immédiate sur l'endpoint public mobile
    resp_remote = client.get("/api/v1/app/config")
    assert resp_remote.status_code == 200
    cfg = resp_remote.json()
    assert cfg["maintenance_mode"]["enabled"] is True
    assert cfg["maintenance_mode"]["message"] == "Maintenance planifiée test unitaire SD"
    assert cfg["version_policy"]["min_version"] == "1.0.1"
    assert cfg["version_policy"]["recommended_version"] == "1.1.0"
    assert cfg["announcement"]["enabled"] is True
    assert cfg["announcement"]["title"] == "Bienvenue sur SD CHAT AI"

    # 4. Rétablissement immédiat pour ne pas bloquer les utilisateurs
    reset_payload = {
        "maintenance_enabled": False,
        "maintenance_message": "",
        "min_version": "1.0.0",
        "recommended_version": "1.0.0",
        "announcement_enabled": False,
        "comment": "Rétablissement post-test",
    }
    resp_reset = client.put("/api/v1/admin/control-center/application", json=reset_payload, headers=admin_headers)
    assert resp_reset.status_code == 200

    # 5. Vérification du journal d'audit
    with db_manager.connect() as conn:
        audit_rows = conn.run(
            """
            SELECT action, target_type, target_id, details
            FROM public.admin_audit_logs
            WHERE action = 'CONTROL_CENTER_MAINTENANCE_UPDATE'
            ORDER BY created_at DESC
            LIMIT 1
            """
        )
        assert len(audit_rows) == 1
        assert audit_rows[0][0] == "CONTROL_CENTER_MAINTENANCE_UPDATE"
        details = audit_rows[0][3]
        assert "old_value" in details
        assert "new_value" in details


def test_control_center_features_and_ai_gateway_update():
    """
    Vérifie la mise à jour des feature flags et de la passerelle IA :
    - Rejet d'un modèle inexistant (HTTP 400)
    - Acceptation d'un modèle actif officiel (HTTP 200)
    - Traçabilité des feature flags
    """
    admin_token = create_admin_access_token("a16a6379-d44a-4f02-9183-99fa6de9d4a7", "sekoudiaby433@gmail.com")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Feature flags
    resp_flags = client.put(
        "/api/v1/admin/control-center/features",
        json={
            "flags": {
                "voice_dictation_enabled": True,
                "experimental_custom_mode": True,
            },
            "comment": "Activation feature flag test",
        },
        headers=admin_headers,
    )
    assert resp_flags.status_code == 200
    assert resp_flags.json()["feature_flags"]["experimental_custom_mode"] is True

    # 2. Modèle IA inconnu -> 400
    resp_unknown_model = client.put(
        "/api/v1/admin/control-center/ai-gateway",
        json={"default_model": "modele-imaginaire-inconnu-xyz"},
        headers=admin_headers,
    )
    assert resp_unknown_model.status_code == 400
    assert "n'existe pas" in resp_unknown_model.json()["detail"].lower()

    # 3. Modèle IA officiel actif -> 200
    resp_valid_ai = client.put(
        "/api/v1/admin/control-center/ai-gateway",
        json={
            "default_model": "gemini-3.8-flash",
            "rate_limit_rpm_free": 20,
            "max_attachment_size_mb": 15,
            "comment": "Validation débit IA",
        },
        headers=admin_headers,
    )
    assert resp_valid_ai.status_code == 200
    assert resp_valid_ai.json()["ai_gateway_config"]["default_model"] == "gemini-3.8-flash"
    assert resp_valid_ai.json()["ai_gateway_config"]["rate_limit_rpm_free"] == 20


def test_control_center_plan_limits_update_preserves_pricing():
    """
    Vérifie la mise à jour des limites d'un forfait (requêtes, OCR)
    tout en préservant strictement les prix et la structure du plan.
    """
    admin_token = create_admin_access_token("a16a6379-d44a-4f02-9183-99fa6de9d4a7", "sekoudiaby433@gmail.com")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    # Lecture préalable du prix du plan 'free'
    with db_manager.connect() as conn:
        before_plan = conn.run("SELECT price_monthly_cents, ai_queries_limit FROM public.plans WHERE id = 'free'")
        assert len(before_plan) == 1
        orig_price, orig_queries = before_plan[0]

    # Mise à jour de la limite de requêtes uniquement
    resp = client.put(
        "/api/v1/admin/control-center/plans",
        json={
            "plan_id": "free",
            "ai_queries_limit": orig_queries,
            "comment": "Vérification non régression forfaits",
        },
        headers=admin_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["plan_id"] == "free"
    assert "before" in data
    assert "after" in data

    # Vérification que le prix n'a absolument pas bougé
    with db_manager.connect() as conn:
        after_plan = conn.run("SELECT price_monthly_cents FROM public.plans WHERE id = 'free'")
        assert after_plan[0][0] == orig_price
