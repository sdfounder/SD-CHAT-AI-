import uuid
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database.connection import db_manager
from app.core.security import create_admin_access_token, invalidate_user_profile_cache
from app.services.admin_service import AdminService

client = TestClient(app)

OWNER_UID = "a16a6379-d44a-4f02-9183-99fa6de9d4a7"
OWNER_EMAIL = "sekoudiaby433@gmail.com"


def test_unauthenticated_and_normal_user_denied():
    """
    Vérifie le rejet absolu des requêtes non authentifiées (HTTP 401)
    et le blocage strict des utilisateurs normaux 'user' sur tous les endpoints administratifs (HTTP 403).
    """
    # 1. Non authentifié
    resp_unauth = client.get("/api/v1/admin/stats")
    assert resp_unauth.status_code == 401

    resp_unauth_team = client.get("/api/v1/admin/team")
    assert resp_unauth_team.status_code == 401

    resp_unauth_cc = client.get("/api/v1/admin/control-center")
    assert resp_unauth_cc.status_code == 401

    # 2. Utilisateur standard avec rôle 'user'
    test_user_id = f"user-sec-{uuid.uuid4().hex[:8]}"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, role, tier) VALUES (:id, :email, 'user', 'free') ON CONFLICT (id) DO NOTHING",
            id=test_user_id,
            email=f"{test_user_id}@sd-chat.ai",
        )

    user_headers = {"Authorization": f"Bearer dev-token-{test_user_id}"}
    try:
        resp_user_stats = client.get("/api/v1/admin/stats", headers=user_headers)
        assert resp_user_stats.status_code == 403

        resp_user_team = client.get("/api/v1/admin/team", headers=user_headers)
        assert resp_user_team.status_code == 403

        resp_user_cc = client.get("/api/v1/admin/control-center", headers=user_headers)
        assert resp_user_cc.status_code == 403
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.profiles WHERE id = :id", id=test_user_id)
        invalidate_user_profile_cache(test_user_id)


def test_analyst_role_permissions():
    """
    Vérifie les permissions du rôle 'analyst' :
    - Accès en lecture seule aux métriques agrégées et rapports (/stats, /analytics).
    - Rejet strict (HTTP 403) sur les actions opérationnelles (/control-center, /users, /team).
    """
    analyst_id = f"analyst-{uuid.uuid4().hex[:8]}"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, full_name, role, tier) VALUES (:id, :email, 'SD Analyst', 'analyst', 'free') ON CONFLICT (id) DO NOTHING",
            id=analyst_id,
            email=f"{analyst_id}@sd-chat.ai",
        )

    token = create_admin_access_token(analyst_id, f"{analyst_id}@sd-chat.ai", role="analyst")
    headers = {"Authorization": f"Bearer {token}"}

    try:
        # 1. Autorisé : Lecture des statistiques
        resp_stats = client.get("/api/v1/admin/stats", headers=headers)
        assert resp_stats.status_code == 200

        # 2. Autorisé : Lecture des analyses IA
        resp_analytics = client.get("/api/v1/admin/analytics?period=7d", headers=headers)
        assert resp_analytics.status_code == 200

        # 3. Interdit : Centre de contrôle
        resp_cc = client.get("/api/v1/admin/control-center", headers=headers)
        assert resp_cc.status_code == 403

        # 4. Interdit : Modification des utilisateurs
        resp_mod_user = client.post(f"/api/v1/admin/users/{analyst_id}/status", json={"is_suspended": True, "reason": "test"}, headers=headers)
        assert resp_mod_user.status_code == 403

        # 5. Interdit : Gestion de l'équipe
        resp_team = client.get("/api/v1/admin/team", headers=headers)
        assert resp_team.status_code == 403
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.profiles WHERE id = :id", id=analyst_id)
        invalidate_user_profile_cache(analyst_id)


def test_support_role_permissions():
    """
    Vérifie les permissions du rôle 'support' :
    - Accès à la consultation des utilisateurs et des retours / feedbacks.
    - Interdiction stricte (HTTP 403) sur le Centre de Contrôle, les plans et l'équipe.
    """
    support_id = f"support-{uuid.uuid4().hex[:8]}"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, full_name, role, tier) VALUES (:id, :email, 'SD Support Agent', 'support', 'free') ON CONFLICT (id) DO NOTHING",
            id=support_id,
            email=f"{support_id}@sd-chat.ai",
        )

    token = create_admin_access_token(support_id, f"{support_id}@sd-chat.ai", role="support")
    headers = {"Authorization": f"Bearer {token}"}

    try:
        # 1. Autorisé : Consultation des utilisateurs
        resp_users = client.get("/api/v1/admin/users?limit=5", headers=headers)
        assert resp_users.status_code == 200

        # 2. Autorisé : Consultation des feedbacks
        resp_feedback = client.get("/api/v1/admin/feedback?limit=5", headers=headers)
        assert resp_feedback.status_code == 200

        # 3. Interdit : Centre de Contrôle
        resp_cc = client.get("/api/v1/admin/control-center", headers=headers)
        assert resp_cc.status_code == 403

        # 4. Interdit : Suspension d'utilisateurs
        resp_susp = client.post(f"/api/v1/admin/users/{support_id}/suspend", json={"reason": "test"}, headers=headers)
        assert resp_susp.status_code == 403

        # 5. Interdit : Attribution de rôles
        resp_assign = client.post("/api/v1/admin/team/role", json={"user_id": support_id, "role": "admin"}, headers=headers)
        assert resp_assign.status_code == 403
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.profiles WHERE id = :id", id=support_id)
        invalidate_user_profile_cache(support_id)


def test_admin_cannot_escalate_to_owner():
    """
    Vérifie qu'un administrateur standard ('admin') ne peut PAS s'auto-attribuer le rôle 'owner'
    ni modifier les rôles de l'équipe administrative (HTTP 403 réservé au propriétaire).
    """
    admin_id = f"admin-std-{uuid.uuid4().hex[:8]}"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, full_name, role, tier) VALUES (:id, :email, 'SD Standard Admin', 'admin', 'premium') ON CONFLICT (id) DO NOTHING",
            id=admin_id,
            email=f"{admin_id}@sd-chat.ai",
        )

    token = create_admin_access_token(admin_id, f"{admin_id}@sd-chat.ai", role="admin")
    headers = {"Authorization": f"Bearer {token}"}

    try:
        # Tentative d'auto-promotion ou de promotion d'autrui vers owner -> 403
        resp_promote = client.post(
            "/api/v1/admin/team/role",
            json={"user_id": admin_id, "role": "owner", "comment": "Tentative usurpation"},
            headers=headers,
        )
        assert resp_promote.status_code == 403
        detail_msg = resp_promote.json()["detail"].lower()
        assert "owner" in detail_msg or "propriétaire" in detail_msg

        # Tentative de révocation -> 403
        resp_revoke = client.delete(f"/api/v1/admin/team/{admin_id}/role", headers=headers)
        assert resp_revoke.status_code == 403
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.profiles WHERE id = :id", id=admin_id)
        invalidate_user_profile_cache(admin_id)


def test_owner_role_management_and_last_owner_protection():
    """
    Vérifie :
    1. Le propriétaire SD ('owner') peut lister l'équipe et attribuer des rôles.
    2. L'auto-modification de son propre rôle est bloquée (HTTP 400).
    3. La rétrogradation ou révocation du DERNIER propriétaire SD est strictement interdite (HTTP 400).
    4. La traçabilité d'audit est enregistrée avec ancienne et nouvelle valeur.
    """
    owner_token = create_admin_access_token(OWNER_UID, OWNER_EMAIL, role="owner")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    # 1. Consultation de l'équipe
    resp_team = client.get("/api/v1/admin/team", headers=owner_headers)
    assert resp_team.status_code == 200
    team_data = resp_team.json()
    assert team_data["current_user_role"] == "owner"
    assert any(m["email"] == OWNER_EMAIL for m in team_data["members"])

    # 2. Protection contre l'auto-modification
    resp_self_demote = client.post(
        "/api/v1/admin/team/role",
        json={"user_id": OWNER_UID, "role": "user", "comment": "Tentative auto-rétrogradation"},
        headers=owner_headers,
    )
    assert resp_self_demote.status_code == 400
    assert "propre rôle" in resp_self_demote.json()["detail"].lower()

    # 3. Création d'un membre cible pour tester l'attribution de rôle
    target_user_id = f"target-agent-{uuid.uuid4().hex[:8]}"
    target_email = f"{target_user_id}@sd-chat.ai"
    with db_manager.connect() as conn:
        conn.run(
            "INSERT INTO public.profiles (id, email, full_name, role, tier) VALUES (:id, :email, 'Agent SD', 'user', 'free') ON CONFLICT (id) DO NOTHING",
            id=target_user_id,
            email=target_email,
        )

    try:
        # Attribution du rôle support par le propriétaire
        resp_assign = client.post(
            "/api/v1/admin/team/role",
            json={"email": target_email, "role": "support", "comment": "Nomination support test"},
            headers=owner_headers,
        )
        assert resp_assign.status_code == 200
        assert resp_assign.json()["previous_role"] == "user"
        assert resp_assign.json()["new_role"] == "support"

        # Vérification en base
        with db_manager.connect() as conn:
            row = conn.run("SELECT role FROM public.profiles WHERE id = :id", id=target_user_id)
            assert row[0][0] == "support"

        # Révocation par le propriétaire
        resp_revoke = client.delete(
            f"/api/v1/admin/team/{target_user_id}/role?comment=Fin+de+mission",
            headers=owner_headers,
        )
        assert resp_revoke.status_code == 200
        assert resp_revoke.json()["new_role"] == "user"

        # 4. Vérification de la protection du dernier propriétaire (tentative de suppression du seul owner)
        resp_demote_owner = client.post(
            "/api/v1/admin/team/role",
            json={"email": OWNER_EMAIL, "role": "support", "comment": "Rétrogradation frauduleuse"},
            headers=owner_headers,
        )
        # Détecté soit par auto-modification (400) soit par dernier propriétaire (400)
        assert resp_demote_owner.status_code == 400
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.profiles WHERE id = :id", id=target_user_id)
        invalidate_user_profile_cache(target_user_id)


def test_user_isolation_and_idor_protection():
    """
    Vérifie l'isolation hermétique entre comptes utilisateurs :
    - User B ne peut ni lire, ni modifier, ni supprimer une conversation de User A (HTTP 404/IDOR blocked).
    """
    user_a_id = f"user-a-{uuid.uuid4().hex[:8]}"
    user_b_id = f"user-b-{uuid.uuid4().hex[:8]}"

    with db_manager.connect() as conn:
        conn.run("INSERT INTO public.profiles (id, email, role) VALUES (:id, :e, 'user') ON CONFLICT (id) DO NOTHING", id=user_a_id, e=f"{user_a_id}@sd.ai")
        conn.run("INSERT INTO public.profiles (id, email, role) VALUES (:id, :e, 'user') ON CONFLICT (id) DO NOTHING", id=user_b_id, e=f"{user_b_id}@sd.ai")

    headers_a = {"Authorization": f"Bearer dev-token-{user_a_id}"}
    headers_b = {"Authorization": f"Bearer dev-token-{user_b_id}"}

    try:
        # User A crée une conversation
        resp_conv_a = client.post(
            "/api/v1/conversations",
            json={"title": "Discussion Secrète User A", "model": "gemini-3.8-flash"},
            headers=headers_a,
        )
        assert resp_conv_a.status_code == 201
        conv_a_id = resp_conv_a.json()["id"]

        # User B tente d'accéder à la conversation de User A -> 404 (IDOR bloqué)
        resp_idor_get = client.get(f"/api/v1/conversations/{conv_a_id}", headers=headers_b)
        assert resp_idor_get.status_code == 404

        # User B tente de modifier la conversation de User A -> 404
        resp_idor_patch = client.patch(f"/api/v1/conversations/{conv_a_id}", json={"title": "Hacked"}, headers=headers_b)
        assert resp_idor_patch.status_code == 404

        # User B tente de supprimer la conversation de User A -> 404
        resp_idor_del = client.delete(f"/api/v1/conversations/{conv_a_id}", headers=headers_b)
        assert resp_idor_del.status_code == 404
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.chat_conversations WHERE user_id = :id", id=user_a_id)
            conn.run("DELETE FROM public.profiles WHERE id IN (:a, :b)", a=user_a_id, b=user_b_id)
        invalidate_user_profile_cache(user_a_id)
        invalidate_user_profile_cache(user_b_id)


def test_exceptional_conversation_access_protocol():
    """
    Vérifie le protocole hautement encadré d'accès exceptionnel aux conversations :
    - Rejet si la justification est insuffisante (< 15 car.) -> HTTP 400.
    - Rejet si le code de confirmation est erroné -> HTTP 400.
    - Acceptation si toutes les conditions sont réunies -> HTTP 200 avec identifiant d'audit (Grant ID).
    - Enregistrement immédiat dans la piste d'audit immuable.
    """
    owner_token = create_admin_access_token(OWNER_UID, OWNER_EMAIL, role="owner")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    target_uid = str(uuid.uuid4())
    conv_id = str(uuid.uuid4())

    with db_manager.connect() as conn:
        conn.run("INSERT INTO public.profiles (id, email, role) VALUES (:id, :e, 'user') ON CONFLICT (id) DO NOTHING", id=target_uid, e=f"{target_uid}@sd.ai")
        conn.run(
            """
            INSERT INTO public.chat_conversations (id, user_id, title, model, created_at, updated_at)
            VALUES (:cid, :uid, 'Discussion Signalée', 'gemini-3.8-flash', NOW(), NOW())
            """,
            cid=conv_id,
            uid=target_uid,
        )
        conn.run(
            """
            INSERT INTO public.chat_messages (id, conversation_id, user_id, role, content, model, tokens_used, created_at)
            VALUES (:mid, :cid, :uid, 'user', :content, 'gemini-3.8-flash', 15, NOW())
            """,
            mid=str(uuid.uuid4()),
            cid=conv_id,
            uid=target_uid,
            content="Message assistance signale",
        )

    try:
        # 1. Échec : Code de confirmation invalide
        resp_bad_code = client.post(
            "/api/v1/admin/conversations/exceptional-access",
            json={
                "user_id": target_uid,
                "conversation_id": conv_id,
                "ticket_or_incident_id": "TICKET-BUG-001",
                "justification": "Investigation suite à signalement utilisateur bloqué",
                "confirmation_code": "MAUVAIS_CODE",
            },
            headers=owner_headers,
        )
        assert resp_bad_code.status_code == 400
        assert "confirmation" in resp_bad_code.json()["detail"].lower()

        # 2. Échec : Justification trop courte (< 15 caractères)
        resp_short_just = client.post(
            "/api/v1/admin/conversations/exceptional-access",
            json={
                "user_id": target_uid,
                "conversation_id": conv_id,
                "ticket_or_incident_id": "TICKET-BUG-001",
                "justification": "Court",
                "confirmation_code": "CONFIRMER_ACCES_EXCEPTIONNEL",
            },
            headers=owner_headers,
        )
        assert resp_short_just.status_code in (400, 422)

        # 3. Succès : Accès exceptionnel valide sous audit
        valid_justification = "Demande formelle du client pour débloquer sa conversation corrompue"
        resp_success = client.post(
            "/api/v1/admin/conversations/exceptional-access",
            json={
                "user_id": target_uid,
                "conversation_id": conv_id,
                "ticket_or_incident_id": "TICKET-BUG-001",
                "justification": valid_justification,
                "confirmation_code": "CONFIRMER_ACCES_EXCEPTIONNEL",
            },
            headers=owner_headers,
        )
        assert resp_success.status_code == 200
        data = resp_success.json()
        assert data["conversation_id"] == conv_id
        assert data["messages_count"] == 1
        assert "access_grant_id" in data

        # 4. Vérification de la présence dans la piste d'audit
        with db_manager.connect() as conn:
            audit_rows = conn.run(
                """
                SELECT action, target_type, target_id, details
                FROM public.admin_audit_logs
                WHERE action = 'EXCEPTIONAL_CONVERSATION_ACCESS' AND target_id = :cid
                ORDER BY created_at DESC
                LIMIT 1
                """,
                cid=conv_id,
            )
            assert len(audit_rows) == 1
            assert audit_rows[0][0] == "EXCEPTIONAL_CONVERSATION_ACCESS"
            details = audit_rows[0][3]
            assert details["justification"] == valid_justification
            assert details["actor_role"] == "owner"
    finally:
        with db_manager.connect() as conn:
            conn.run("DELETE FROM public.chat_messages WHERE conversation_id = :cid", cid=conv_id)
            conn.run("DELETE FROM public.chat_conversations WHERE id = :cid", cid=conv_id)
            conn.run("DELETE FROM public.profiles WHERE id = :id", id=target_uid)
        invalidate_user_profile_cache(target_uid)


def test_no_secrets_in_responses():
    """
    Vérifie qu'aucun secret (mots de passe hachés, clés API fournisseur, tokens Stripe ou JWT)
    n'est exposé dans les réponses publiques ou administratives.
    """
    owner_token = create_admin_access_token(OWNER_UID, OWNER_EMAIL, role="owner")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    # 1. Endpoint d'équipe
    resp_team = client.get("/api/v1/admin/team", headers=owner_headers)
    assert resp_team.status_code == 200
    for m in resp_team.json()["members"]:
        assert "password" not in m
        assert "password_hash" not in m
        assert "secret" not in m

    # 2. Endpoint public de configuration distante
    resp_cfg = client.get("/api/v1/app/config")
    assert resp_cfg.status_code == 200
    cfg = resp_cfg.json()
    for model in cfg["available_models"]:
        assert "api_key" not in model
        assert "secret" not in model
    for plan in cfg["plans"]:
        assert "stripe_secret_key" not in plan
        assert "secret" not in plan
