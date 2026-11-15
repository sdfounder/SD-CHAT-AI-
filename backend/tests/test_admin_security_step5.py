import uuid
import time
import jwt
from datetime import datetime, timezone, timedelta
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import db_manager
from app.core.config import settings
from app.core.security import create_admin_access_token, invalidate_user_profile_cache
from app.services.admin_service import AdminService

client = TestClient(app)

OWNER_UID = "a16a6379-d44a-4f02-9183-99fa6de9d4a7"
OWNER_EMAIL = "sekoudiaby433@gmail.com"


def test_admin_authentication_and_invalid_passwords():
    """Vérifie l'authentification et le rejet des mauvais mots de passe."""
    # 1. Mauvais mot de passe -> HTTP 401
    resp_bad = client.post(
        "/api/v1/admin/auth/login",
        json={"email": OWNER_EMAIL, "password": "WrongPassword!2026"}
    )
    assert resp_bad.status_code == 401
    assert "incorrect" in resp_bad.json()["detail"].lower() or "invalide" in resp_bad.json()["detail"].lower()

    # 2. Compte inexistant -> HTTP 401
    resp_unknown = client.post(
        "/api/v1/admin/auth/login",
        json={"email": "nonexistent@sd-media.com", "password": "SomePassword123"}
    )
    assert resp_unknown.status_code == 401

    # 3. Authentification officielle valide
    creds = AdminService._read_admin_secret_file()
    resp_valid = client.post(
        "/api/v1/admin/auth/login",
        json={"email": creds["email"], "password": creds["password"]}
    )
    assert resp_valid.status_code == 200
    data = resp_valid.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["admin"]["role"] in ("admin", "owner")


def test_forged_and_tampered_jwt_tokens_rejected_with_401():
    """
    Vérifie qu'aucun jeton falsifié (signé avec une fausse clé ou sans signature)
    ne peut contourner la sécurité, et qu'il est strictement rejeté avec HTTP 401.
    """
    # 1. Jeton falsifié signé avec un faux secret
    expire = datetime.now(timezone.utc) + timedelta(hours=2)
    forged_token = jwt.encode(
        {"sub": OWNER_UID, "email": OWNER_EMAIL, "role": "owner", "exp": int(expire.timestamp())},
        "bad-attacker-secret-key-1234567890",
        algorithm="HS256"
    )
    resp_forged = client.get("/api/v1/admin/stats", headers={"Authorization": f"Bearer {forged_token}"})
    assert resp_forged.status_code == 401
    assert "invalide" in resp_forged.json()["detail"].lower() or "signature" in resp_forged.json()["detail"].lower()

    # 2. Jeton malformé
    resp_malformed = client.get("/api/v1/admin/stats", headers={"Authorization": "Bearer this-is-not-a-valid-jwt"})
    assert resp_malformed.status_code == 401

    # 3. Format header invalide (sans 'Bearer')
    resp_no_bearer = client.get("/api/v1/admin/stats", headers={"Authorization": forged_token})
    assert resp_no_bearer.status_code == 401


def test_expired_admin_jwt_session_rejected_with_401():
    """Vérifie que les sessions administratives expirées sont rejetées avec HTTP 401 spécifique."""
    secret = settings.supabase_jwt_secret or "super-secret-jwt-token-sd-dev-2026"
    past_time = datetime.now(timezone.utc) - timedelta(hours=1)
    expired_token = jwt.encode(
        {"sub": OWNER_UID, "email": OWNER_EMAIL, "role": "owner", "exp": int(past_time.timestamp())},
        secret,
        algorithm="HS256"
    )
    resp = client.get("/api/v1/admin/stats", headers={"Authorization": f"Bearer {expired_token}"})
    assert resp.status_code == 401
    assert "expiré" in resp.json()["detail"].lower()


def test_unauthenticated_and_standard_user_access_blocked():
    """Vérifie le blocage des requêtes sans authentification et des utilisateurs standard."""
    # 1. Non authentifié
    endpoints = [
        "/api/v1/admin/stats",
        "/api/v1/admin/users",
        "/api/v1/admin/team",
        "/api/v1/admin/control-center",
        "/api/v1/admin/incidents",
        "/api/v1/admin/alerts",
        "/api/v1/admin/logs/audit",
    ]
    for ep in endpoints:
        resp = client.get(ep)
        assert resp.status_code == 401, f"Expected 401 for unauthenticated {ep}, got {resp.status_code}"

    # 2. Utilisateur standard avec rôle 'user'
    test_user_id = f"user-audit-{uuid.uuid4().hex[:8]}"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, role, tier) VALUES (:id, :email, 'user', 'free') ON CONFLICT (id) DO NOTHING",
            id=test_user_id,
            email=f"{test_user_id}@sd-chat.ai",
        )

    user_headers = {"Authorization": f"Bearer dev-token-{test_user_id}"}
    try:
        for ep in endpoints:
            resp = client.get(ep, headers=user_headers)
            assert resp.status_code == 403, f"Expected 403 for user role on {ep}, got {resp.status_code}"
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.profiles WHERE id = :id", id=test_user_id)
        invalidate_user_profile_cache(test_user_id)


def test_rbac_analyst_and_support_granularity():
    """Vérifie l'étanchéité fine des rôles (Analyst, Support, Admin, Owner)."""
    analyst_id = f"analyst-sec-{uuid.uuid4().hex[:8]}"
    support_id = f"support-sec-{uuid.uuid4().hex[:8]}"

    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, full_name, role, tier) VALUES (:id, :email, 'Analyst Test', 'analyst', 'free')",
            id=analyst_id, email=f"{analyst_id}@sd-chat.ai"
        )
        conn.run(
            "INSERT INTO public.profiles (id, email, full_name, role, tier) VALUES (:id, :email, 'Support Test', 'support', 'free')",
            id=support_id, email=f"{support_id}@sd-chat.ai"
        )

    analyst_token = create_admin_access_token(analyst_id, f"{analyst_id}@sd-chat.ai", role="analyst")
    support_token = create_admin_access_token(support_id, f"{support_id}@sd-chat.ai", role="support")
    analyst_headers = {"Authorization": f"Bearer {analyst_token}"}
    support_headers = {"Authorization": f"Bearer {support_token}"}

    try:
        # Analyst : autorisé en lecture stats/analytics
        assert client.get("/api/v1/admin/stats", headers=analyst_headers).status_code == 200
        assert client.get("/api/v1/admin/analytics", headers=analyst_headers).status_code == 200
        # Analyst : interdit sur gestion utilisateurs, configuration ou équipe
        assert client.get("/api/v1/admin/users", headers=analyst_headers).status_code == 403
        assert client.get("/api/v1/admin/control-center", headers=analyst_headers).status_code == 403
        assert client.get("/api/v1/admin/team", headers=analyst_headers).status_code == 403

        # Support : autorisé sur users et incidents
        assert client.get("/api/v1/admin/users", headers=support_headers).status_code == 200
        assert client.get("/api/v1/admin/incidents", headers=support_headers).status_code == 200
        # Support : interdit sur le centre de contrôle et les rôles d'équipe
        assert client.get("/api/v1/admin/control-center", headers=support_headers).status_code == 403
        assert client.post("/api/v1/admin/team/role", json={"user_id": support_id, "role": "admin"}, headers=support_headers).status_code == 403
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.profiles WHERE id IN (:aid, :sid)", aid=analyst_id, sid=support_id)
        invalidate_user_profile_cache(analyst_id)
        invalidate_user_profile_cache(support_id)


def test_no_sensitive_secrets_exposed_in_responses():
    """Vérifie qu'aucun secret, mot de passe ou clé brute n'est retourné par les API administratives."""
    owner_token = create_admin_access_token(OWNER_UID, OWNER_EMAIL, role="owner")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    # 1. Providers IA
    resp_prov = client.get("/api/v1/admin/ai/providers", headers=owner_headers)
    assert resp_prov.status_code == 200
    for prov in resp_prov.json():
        if prov.get("masked_api_key"):
            assert not prov["masked_api_key"].startswith("AIzaSy") or "..." in prov["masked_api_key"]
            assert len(prov["masked_api_key"]) < 25

    # 2. Liste des membres d'équipe
    resp_team = client.get("/api/v1/admin/team", headers=owner_headers)
    assert resp_team.status_code == 200
    for m in resp_team.json()["members"]:
        assert "password" not in m
        assert "password_hash" not in m

    # 3. Catalogue des plans
    resp_plans = client.get("/api/v1/admin/gateway/plans", headers=owner_headers)
    assert resp_plans.status_code == 200
    for plan in resp_plans.json():
        assert "stripe_secret_key" not in plan


def test_all_public_tables_have_rls_enabled():
    """Vérifie que 100% des tables dans public ont RLS activé (relrowsecurity = True)."""
    with db_manager.connect() as conn:
        rows = conn.run(
            """
            SELECT c.relname
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity = false
            """
        )
        assert len(rows) == 0, f"Les tables suivantes n'ont pas RLS activé : {[r[0] for r in rows]}"

        # Vérification spécifique sur operational_incidents
        inc_rows = conn.run(
            """
            SELECT relrowsecurity
            FROM pg_class
            WHERE relname = 'operational_incidents'
            """
        )
        assert inc_rows and inc_rows[0][0] is True


def test_admin_sensitive_actions_audit_logging():
    """Vérifie que chaque action administrative sensible génère un enregistrement dans admin_audit_logs."""
    owner_token = create_admin_access_token(OWNER_UID, OWNER_EMAIL, role="owner")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    test_uid = f"audit-user-{uuid.uuid4().hex[:8]}"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, full_name, role, tier) VALUES (:id, :email, 'Audit User', 'user', 'free')",
            id=test_uid, email=f"{test_uid}@sd-chat.ai"
        )

    try:
        # Action sensible : modification du tier utilisateur
        resp_tier = client.post(
            f"/api/v1/admin/users/{test_uid}/tier",
            json={"tier": "premium"},
            headers=owner_headers
        )
        assert resp_tier.status_code == 200

        # Vérification dans admin_audit_logs
        with db_manager.connect() as conn:
            log_rows = conn.run(
                """
                SELECT action, target_type, target_id, details
                FROM public.admin_audit_logs
                WHERE target_id = :uid AND action = 'CHANGE_USER_TIER'
                ORDER BY created_at DESC LIMIT 1
                """,
                uid=test_uid
            )
            assert len(log_rows) == 1
            assert log_rows[0][0] == "CHANGE_USER_TIER"
            assert log_rows[0][3]["new_tier"] == "premium"
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.admin_audit_logs WHERE target_id = :uid", uid=test_uid)
            conn.run("DELETE FROM public.profiles WHERE id = :id", id=test_uid)
        invalidate_user_profile_cache(test_uid)
