import uuid
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import db_manager
from app.core.security import create_admin_access_token
from app.ai.models_catalog import ModelsCatalog
from app.ai.gateway.circuit_breaker import circuit_breaker
from app.ai.gateway.router import ai_gateway_router
from app.schemas.admin_schemas import AiObservabilityThresholds

client = TestClient(app)


def test_models_catalog_cost_and_pricing_info():
    """
    Vérifie le calcul unitaire des coûts réels et la restitution des fiches tarifaires.
    En l'absence de tarif pour un modèle inconnu, 'has_pricing' est False et le coût est 0.0.
    """
    # 1. Modèle Gemini officiel (0.075 input / 0.30 output per million)
    pricing_gemini = ModelsCatalog.get_pricing_info("gemini-3.8-flash")
    assert pricing_gemini["has_pricing"] is True
    assert pricing_gemini["currency"] == "USD"
    assert pricing_gemini["cost_input_per_million"] == 0.075
    assert pricing_gemini["cost_output_per_million"] == 0.30
    assert "effective_date" in pricing_gemini

    # 1M input + 1M output = 0.075 + 0.30 = 0.375 USD
    cost = ModelsCatalog.calculate_cost("gemini-3.8-flash", 1_000_000, 1_000_000)
    assert cost == 0.375

    # 10k input + 2k output = 0.00075 + 0.0006 = 0.00135 USD
    cost_small = ModelsCatalog.calculate_cost("gemini-3.8-flash", 10_000, 2_000)
    assert cost_small == 0.00135

    # 2. Modèle inconnu / non tarifé
    pricing_unknown = ModelsCatalog.get_pricing_info("unknown-custom-model-x")
    assert pricing_unknown["has_pricing"] is False
    assert pricing_unknown["cost_input_per_million"] == 0.0
    assert pricing_unknown["cost_output_per_million"] == 0.0
    cost_unknown = ModelsCatalog.calculate_cost("unknown-custom-model-x", 5000, 1000)
    assert cost_unknown == 0.0


def test_circuit_breaker_error_inspection():
    """Vérifie l'enregistrement et la restitution de la dernière erreur d'un fournisseur."""
    dummy_provider = f"dummy_{uuid.uuid4().hex[:6]}"
    circuit_breaker.record_failure(dummy_provider, "503 Service Unavailable - upstream timeout")
    assert circuit_breaker.get_last_error(dummy_provider) == "503 Service Unavailable - upstream timeout"

    circuit_breaker.record_success(dummy_provider)
    assert circuit_breaker.get_last_error(dummy_provider) is None


def test_admin_thresholds_endpoints_auth_and_crud():
    """
    Vérifie les permissions (401, 403) et le cycle de vie de configuration des seuils
    d'observabilité IA (GET, PUT) avec traçabilité dans le journal d'audit.
    """
    # 1. Non authentifié -> 401
    resp_unauth = client.get("/api/v1/admin/ai/observability/thresholds")
    assert resp_unauth.status_code == 401

    # 2. Utilisateur non-admin -> 403
    test_user_uid = f"user-{uuid.uuid4().hex[:8]}"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, role) VALUES (:id, :email, 'user') ON CONFLICT (id) DO NOTHING",
            id=test_user_uid,
            email=f"{test_user_uid}@sd-chat.ai"
        )
    user_headers = {"Authorization": f"Bearer dev-token-{test_user_uid}"}
    resp_forbidden = client.get("/api/v1/admin/ai/observability/thresholds", headers=user_headers)
    assert resp_forbidden.status_code == 403

    # 3. Administrateur authentifié -> GET 200
    admin_token = create_admin_access_token("a16a6379-d44a-4f02-9183-99fa6de9d4a7", "sekoudiaby433@gmail.com")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    resp_get = client.get("/api/v1/admin/ai/observability/thresholds", headers=admin_headers)
    assert resp_get.status_code == 200
    current_data = resp_get.json()
    assert "max_failure_rate_pct" in current_data
    assert "max_latency_ms" in current_data
    assert "max_daily_cost_usd" in current_data
    assert "max_fallback_rate_pct" in current_data

    # 4. Modification des seuils par l'administrateur -> PUT 200
    update_payload = {
        "max_failure_rate_pct": 12.5,
        "max_latency_ms": 3200,
        "max_daily_cost_usd": 150.0,
        "max_fallback_rate_pct": 8.0,
        "auto_fallback_enabled": True
    }
    resp_put = client.put("/api/v1/admin/ai/observability/thresholds", json=update_payload, headers=admin_headers)
    assert resp_put.status_code == 200
    updated_data = resp_put.json()
    assert updated_data["max_failure_rate_pct"] == 12.5
    assert updated_data["max_latency_ms"] == 3200
    assert updated_data["max_daily_cost_usd"] == 150.0

    # 5. Vérification de l'entrée dans le journal d'audit
    with db_manager.connect() as conn:
        audit_rows = conn.run(
            """
            SELECT action, target_type, target_id
            FROM public.admin_audit_logs
            WHERE action = 'UPDATE_AI_ALERT_THRESHOLDS'
            ORDER BY created_at DESC
            LIMIT 1
            """
        )
        assert len(audit_rows) == 1
        assert audit_rows[0][0] == "UPDATE_AI_ALERT_THRESHOLDS"
        assert audit_rows[0][1] == "ai_gateway"

    # Nettoyage
    with db_manager.connect() as conn:
        conn.run("DELETE FROM public.profiles WHERE id = :id", id=test_user_uid)


def test_ai_gateway_multi_attempt_telemetry_recording():
    """
    Vérifie l'enregistrement détaillé des colonnes multi-tentatives et fallbacks
    (request_id, attempt_number, is_fallback, fallback_reason, error_category).
    """
    test_req_id = f"test-req-{uuid.uuid4().hex[:12]}"
    test_user_id = f"test-user-{uuid.uuid4().hex[:8]}"

    # Enregistrer une tentative 1 (échec initial)
    ai_gateway_router._record_metrics_safe(
        conversation_id=None,
        user_id=test_user_id,
        user_tier="free",
        provider="gemini",
        model="gemini-3.8-flash",
        prompt_tokens=100,
        completion_tokens=0,
        latency_ms=1250,
        ttft_ms=0,
        status="error",
        error_message="503 Service Unavailable",
        request_id=test_req_id,
        attempt_number=1,
        is_fallback=False,
        fallback_reason=None,
        error_category="upstream_5xx",
        http_status_code=503,
    )

    # Enregistrer une tentative 2 (succès via fallback)
    ai_gateway_router._record_metrics_safe(
        conversation_id=None,
        user_id=test_user_id,
        user_tier="free",
        provider="openai",
        model="gpt-4o-mini",
        prompt_tokens=100,
        completion_tokens=50,
        latency_ms=850,
        ttft_ms=250,
        status="success",
        error_message=None,
        request_id=test_req_id,
        attempt_number=2,
        is_fallback=True,
        fallback_reason="Tentative 1 (gemini/gemini-3.8-flash) a échoué: upstream_5xx - 503 Service Unavailable",
        error_category=None,
        http_status_code=200,
    )

    # Vérification en base de données
    with db_manager.connect() as conn:
        rows = conn.run(
            """
            SELECT request_id, attempt_number, is_fallback, fallback_reason, error_category, provider, model, status, estimated_cost_usd
            FROM public.ai_request_metrics
            WHERE request_id = :rid
            ORDER BY attempt_number ASC
            """,
            rid=test_req_id
        )
        assert len(rows) == 2

        # Tentative 1
        att1 = rows[0]
        assert att1[0] == test_req_id
        assert att1[1] == 1
        assert att1[2] is False
        assert att1[3] is None
        assert att1[4] == "upstream_5xx"
        assert att1[5] == "gemini"
        assert att1[7] == "error"

        # Tentative 2
        att2 = rows[1]
        assert att2[0] == test_req_id
        assert att2[1] == 2
        assert att2[2] is True
        assert "Tentative 1" in att2[3]
        assert att2[5] == "openai"
        assert att2[6] == "gpt-4o-mini"
        assert att2[7] == "success"
        assert att2[8] > 0.0  # Coût calculé automatiquement

        # Nettoyage
        conn.run("DELETE FROM public.ai_request_metrics WHERE request_id = :rid", rid=test_req_id)


def test_admin_analytics_contains_cost_status_and_health():
    """
    Vérifie que la liste des providers dans l'endpoint analytics enrichit chaque modèle
    avec le statut tarifaire ('estimated' ou 'insufficient_data'), le statut de santé,
    le nombre de tentatives et les fallbacks.
    """
    admin_token = create_admin_access_token("a16a6379-d44a-4f02-9183-99fa6de9d4a7", "sekoudiaby433@gmail.com")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    resp = client.get("/api/v1/admin/analytics?period=7d", headers=admin_headers)
    assert resp.status_code == 200
    providers = resp.json()["providers"]
    assert len(providers) >= 1

    for p in providers:
        assert "provider" in p
        assert "model" in p
        assert "attempts_count" in p
        assert "fallbacks_count" in p
        assert "cost_status" in p
        assert p["cost_status"] in ("estimated", "insufficient_data")
        assert "health_status" in p
        assert p["health_status"] in ("available", "degraded", "unavailable", "unknown")
