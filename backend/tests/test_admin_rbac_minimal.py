"""Tests RBAC autonomes (100% hors-ligne) pour les 27 routes administrateur
et la cohérence is_super_admin dans AdminService.assign_or_update_role.
"""

from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import (
    create_admin_access_token,
    generate_csrf_token,
)

SESSION_COOKIE_NAME = settings.sd_chat_session_cookie_name
CSRF_COOKIE_NAME = settings.sd_chat_csrf_cookie_name
CSRF_HEADER_NAME = "X-CSRF-Token"
from app.main import app
from app.schemas.admin_schemas import (
    AdminAlertsResponse,
    AdminAnalyticsResponse,
    AdminFeedbackListResponse,
    AdminStatsResponse,
    AdminUsersListResponse,
    AiProviderConfig,
    AssignRoleRequest,
    QuotaSettings,
    SystemSettingsResponse,
)
from app.services.admin_service import AdminService

client = TestClient(app)

NOW = datetime(2026, 11, 15, 12, 0, 0, tzinfo=timezone.utc)


def _make_fake_db(profiles: dict, admin_creds: dict, fail_on: str | None = None):
    """Fabrique un gestionnaire DB en mémoire simulant BEGIN/COMMIT/ROLLBACK."""
    state = {"committed": 0, "rolled_back": 0, "queries": []}

    class _FakeConn:
        def __init__(self, snap_profiles, snap_creds):
            self._profiles = snap_profiles
            self._creds = snap_creds

        def run(self, sql: str, **params):
            normalized = " ".join(sql.split())
            state["queries"].append((normalized, params))

            if fail_on and fail_on in normalized:
                raise RuntimeError(f"Simulated DB failure on: {fail_on}")

            # get_current_user / get_current_admin_user lookups
            if "FROM public.profiles p LEFT JOIN public.admin_credentials c" in normalized:
                uid = params["uid"]
                prof = self._profiles.get(uid)
                if not prof:
                    return []
                cred = self._creds.get(uid)
                is_super = cred["is_super_admin"] if cred else None
                return [(prof["role"], prof.get("is_suspended", False), is_super)]

            if "SELECT role, is_suspended FROM public.profiles WHERE id = :uid" in normalized:
                prof = self._profiles.get(params["uid"])
                if not prof:
                    return []
                return [(prof["role"], prof.get("is_suspended", False))]

            if "SELECT id, email, full_name, role FROM public.profiles WHERE id = :uid" in normalized:
                uid = params["uid"]
                prof = self._profiles.get(uid)
                return [(uid, prof["email"], prof.get("full_name", "Staff"), prof["role"])] if prof else []

            if "SELECT id, email, full_name, role FROM public.profiles WHERE LOWER(email) = :email" in normalized:
                email = params["email"]
                for uid, prof in self._profiles.items():
                    if prof["email"].lower() == email:
                        return [(uid, prof["email"], prof.get("full_name", "Staff"), prof["role"])]
                return []

            if "SELECT COUNT(*) FROM public.profiles WHERE role = 'owner'" in normalized:
                cnt = sum(1 for p in self._profiles.values() if p.get("role") == "owner")
                return [(cnt,)]

            if normalized.startswith("UPDATE public.profiles SET role = :new_role"):
                uid = params["uid"]
                if uid in self._profiles:
                    self._profiles[uid]["role"] = params["new_role"]
                return []

            if "INSERT INTO public.admin_credentials" in normalized:
                uid = params["uid"]
                self._creds[uid] = {"email": params["email"], "is_super_admin": True}
                return []

            if normalized.startswith("UPDATE public.admin_credentials SET is_super_admin = false"):
                uid = params["uid"]
                if uid in self._creds:
                    self._creds[uid]["is_super_admin"] = False
                return []

            if normalized.startswith("DELETE FROM public.admin_credentials WHERE id = :uid"):
                self._creds.pop(params["uid"], None)
                return []

            if "INSERT INTO public.admin_audit_logs" in normalized:
                return []

            return []

    @contextmanager
    def _connect():
        # Snapshot pour simuler un vrai ROLLBACK transactionnel en cas d'erreur
        snap_p = {k: dict(v) for k, v in profiles.items()}
        snap_c = {k: dict(v) for k, v in admin_creds.items()}
        conn = _FakeConn(snap_p, snap_c)
        try:
            yield conn
        except Exception:
            state["rolled_back"] += 1
            raise
        else:
            profiles.clear()
            profiles.update(snap_p)
            admin_creds.clear()
            admin_creds.update(snap_c)
            state["committed"] += 1

    return _connect, state


# Les 27 routes initiales de ffb3ede et les rôles autorisés attendus
ROUTES_27 = [
    ("GET", "/api/v1/admin/auth/me", None, {"owner", "admin", "support", "analyst"}),
    ("GET", "/api/v1/admin/stats", None, {"owner", "admin", "support", "analyst"}),
    ("GET", "/api/v1/admin/analytics", None, {"owner", "admin", "support", "analyst"}),
    ("GET", "/api/v1/admin/users", None, {"owner", "admin", "support"}),
    ("POST", "/api/v1/admin/users/u-1/status", {"is_suspended": True, "reason": "test"}, {"owner", "admin"}),
    ("POST", "/api/v1/admin/users/u-1/suspend", {"reason": "test"}, {"owner", "admin"}),
    ("POST", "/api/v1/admin/users/u-1/block", {"reason": "test"}, {"owner", "admin"}),
    ("POST", "/api/v1/admin/users/u-1/unblock", None, {"owner", "admin"}),
    ("POST", "/api/v1/admin/users/u-1/tier", {"tier": "premium"}, {"owner", "admin"}),
    ("GET", "/api/v1/admin/subscriptions", None, {"owner", "admin"}),
    ("GET", "/api/v1/admin/ai/providers", None, {"owner", "admin", "analyst"}),
    ("GET", "/api/v1/admin/ai/quotas", None, {"owner", "admin"}),
    ("PATCH", "/api/v1/admin/ai/quotas", {"free_messages_limit": 20}, {"owner", "admin"}),
    ("GET", "/api/v1/admin/logs/errors", None, {"owner", "admin"}),
    ("GET", "/api/v1/admin/logs/audit", None, {"owner", "admin"}),
    ("GET", "/api/v1/admin/gateway/status", None, {"owner", "admin"}),
    ("POST", "/api/v1/admin/gateway/providers/gemini/toggle?disabled=false", None, {"owner", "admin"}),
    ("POST", "/api/v1/admin/gateway/providers/gemini/test", None, {"owner", "admin"}),
    ("GET", "/api/v1/admin/gateway/models", None, {"owner", "admin"}),
    ("GET", "/api/v1/admin/gateway/plans", None, {"owner", "admin"}),
    ("PATCH", "/api/v1/admin/gateway/plans/free", {"ai_queries_limit": 20}, {"owner", "admin"}),
    ("GET", "/api/v1/admin/feedback", None, {"owner", "admin", "support"}),
    ("PATCH", "/api/v1/admin/feedback/fb-1/status", {"status": "resolved"}, {"owner", "admin", "support"}),
    ("POST", "/api/v1/admin/feedback/fb-1/reply", {"reply": "Merci pour votre retour."}, {"owner", "admin"}),
    ("GET", "/api/v1/admin/alerts", None, {"owner", "admin", "support"}),
    ("GET", "/api/v1/admin/settings", None, {"owner", "admin"}),
    ("PATCH", "/api/v1/admin/settings", {"key": "maintenance_mode", "value": {"enabled": False}}, {"owner", "admin"}),
]


@pytest.fixture
def patched_admin_env():
    profiles = {
        "uid-owner": {"email": "owner@sd-chat.ai", "full_name": "Owner", "role": "owner", "is_suspended": False},
        "uid-admin": {"email": "admin@sd-chat.ai", "full_name": "Admin", "role": "admin", "is_suspended": False},
        "uid-support": {"email": "support@sd-chat.ai", "full_name": "Support", "role": "support", "is_suspended": False},
        "uid-analyst": {"email": "analyst@sd-chat.ai", "full_name": "Analyst", "role": "analyst", "is_suspended": False},
        "uid-user": {"email": "user@sd-chat.ai", "full_name": "User", "role": "user", "is_suspended": False},
    }
    admin_creds = {
        "uid-owner": {"email": "owner@sd-chat.ai", "is_super_admin": True},
        "uid-admin": {"email": "admin@sd-chat.ai", "is_super_admin": False},
    }
    fake_connect, _ = _make_fake_db(profiles, admin_creds)

    dummy_stats = AdminStatsResponse(
        total_users=1,
        active_users_24h=1,
        active_users_7d=1,
        total_conversations=0,
        total_messages=0,
        total_attachments=0,
        free_users_count=1,
        premium_users_count=0,
        suspended_users_count=0,
        total_tokens_estimated=0,
        total_gemini_requests_today=0,
        stripe_active_subscriptions=0,
        stripe_mrr_eur=0.0,
    )
    dummy_analytics = AdminAnalyticsResponse.model_construct(
        period="7d",
        tier_filter="all",
        provider_filter="all",
        summary={},
        time_series=[],
        tier_breakdown={},
        quota_analytics={},
        performance={},
        errors_analytics={},
        conversations_attachments={},
        providers={},
    )
    dummy_users = AdminUsersListResponse(users=[], total_count=0, page=1, limit=20)
    dummy_feedback = AdminFeedbackListResponse(feedback=[], total_count=0, page=1, limit=20)
    dummy_alerts = AdminAlertsResponse(alerts=[], total_unread=0)
    dummy_settings = SystemSettingsResponse(settings={"maintenance_mode": {"enabled": False}})
    dummy_providers = [
        AiProviderConfig(
            id="gemini_v1",
            name="Google Gemini V1",
            provider_type="gemini",
            is_active=True,
            model_name="gemini-3.8-flash",
            status="Opérationnel",
            masked_api_key="AIza...1234",
            description="Test",
        )
    ]

    class _FakeProvider:
        async def health_check(self):
            return {"status": "ok", "latency_ms": 12}

        async def validate_credentials(self):
            return True

    patches = [
        patch("app.database.connection.db_manager.connect", side_effect=fake_connect),
        patch("app.services.admin_service.AdminService.get_stats", return_value=dummy_stats),
        patch("app.services.admin_service.AdminService.get_analytics", return_value=dummy_analytics),
        patch("app.services.admin_service.AdminService.list_users", return_value=dummy_users),
        patch("app.services.admin_service.AdminService.update_user_status", return_value={"ok": True}),
        patch("app.services.admin_service.AdminService.suspend_user", return_value={"ok": True}),
        patch("app.services.admin_service.AdminService.block_user", return_value={"ok": True}),
        patch("app.services.admin_service.AdminService.unblock_user", return_value={"ok": True}),
        patch("app.services.admin_service.AdminService.update_user_tier", return_value={"ok": True}),
        patch("app.services.admin_service.AdminService.list_subscriptions", return_value=[]),
        patch("app.services.admin_service.AdminService.get_ai_providers", return_value=dummy_providers),
        patch("app.services.admin_service.AdminService.get_quota_settings", return_value=QuotaSettings()),
        patch("app.services.admin_service.AdminService.update_quota_settings", return_value=QuotaSettings()),
        patch("app.services.admin_service.AdminService.list_error_logs", return_value=[]),
        patch("app.services.admin_service.AdminService.list_audit_logs", return_value=[]),
        patch("app.services.admin_service.AdminService.list_feedback", return_value=dummy_feedback),
        patch("app.services.admin_service.AdminService.update_feedback_status", return_value={"ok": True}),
        patch("app.services.admin_service.AdminService.reply_feedback", return_value={"ok": True}),
        patch("app.services.admin_service.AdminService.get_alerts", return_value=dummy_alerts),
        patch("app.services.admin_service.AdminService.get_settings", return_value=dummy_settings),
        patch("app.services.admin_service.AdminService.update_setting", return_value={"ok": True}),
        patch("app.services.admin_service.AdminService.update_plan", return_value={"id": "free"}),
        patch("app.ai.gateway.ai_gateway_router.get_provider_instance", return_value=_FakeProvider()),
        patch("app.ai.gateway.ai_gateway_router.get_all_provider_statuses", return_value=[]),
        patch("app.api.v1.endpoints.admin.circuit_breaker.set_manual_override", return_value=None),
        patch("app.ai.models_catalog.ModelsCatalog.list_all_models_for_admin", return_value=[]),
    ]
    with ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        yield profiles, admin_creds


def test_all_27_routes_matrix_and_unauthenticated(patched_admin_env):
    """Vérifie les 27 routes sur 6 situations : unauth, user, analyst, support, admin, owner."""
    assert len(ROUTES_27) == 27

    tokens = {
        role: create_admin_access_token(f"uid-{role}", f"{role}@sd-chat.ai", role=role)
        for role in ("owner", "admin", "support", "analyst", "user")
    }

    for method, path, payload, allowed_roles in ROUTES_27:
        # 1. Non authentifié -> 401
        resp_unauth = client.request(method, path, json=payload)
        assert resp_unauth.status_code == 401, f"{method} {path} unauth -> {resp_unauth.status_code}"

        # 2. Utilisateur standard -> 403
        resp_user = client.request(
            method, path, json=payload, headers={"Authorization": f"Bearer {tokens['user']}"}
        )
        assert resp_user.status_code == 403, f"{method} {path} user -> {resp_user.status_code}"

        # 3. 4 rôles staff
        for role in ("owner", "admin", "support", "analyst"):
            resp = client.request(
                method, path, json=payload, headers={"Authorization": f"Bearer {tokens[role]}"}
            )
            if role in allowed_roles:
                assert resp.status_code == 200, (
                    f"{method} {path} pour '{role}' attendu 200, reçu {resp.status_code}: {resp.text}"
                )
            else:
                assert resp.status_code == 403, (
                    f"{method} {path} pour '{role}' attendu 403, reçu {resp.status_code}: {resp.text}"
                )


def test_is_super_admin_cannot_elevate_support_or_analyst(patched_admin_env):
    """is_super_admin=True ne doit jamais élever support ou analyst au rang owner."""
    _, admin_creds = patched_admin_env
    admin_creds["uid-support"] = {"email": "support@sd-chat.ai", "is_super_admin": True}
    admin_creds["uid-analyst"] = {"email": "analyst@sd-chat.ai", "is_super_admin": True}

    for role in ("support", "analyst"):
        tok = create_admin_access_token(f"uid-{role}", f"{role}@sd-chat.ai", role=role)
        headers = {"Authorization": f"Bearer {tok}"}

        me = client.get("/api/v1/admin/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["role"] == role

        assert client.get("/api/v1/admin/subscriptions", headers=headers).status_code == 403
        assert client.patch(
            "/api/v1/admin/settings",
            json={"key": "maintenance_mode", "value": {"enabled": False}},
            headers=headers,
        ).status_code == 403


def test_admin_cannot_promote_to_owner_or_manage_team(patched_admin_env):
    """Un rôle admin ne peut jamais promouvoir un compte en owner ni gérer les rôles."""
    admin_tok = create_admin_access_token("uid-admin", "admin@sd-chat.ai", role="admin")
    headers = {"Authorization": f"Bearer {admin_tok}"}

    resp_assign = client.post(
        "/api/v1/admin/team/role",
        json={"user_id": "uid-user", "role": "owner", "comment": "tentative escalade"},
        headers=headers,
    )
    assert resp_assign.status_code == 403

    resp_revoke = client.delete("/api/v1/admin/team/uid-owner/role", headers=headers)
    assert resp_revoke.status_code == 403

    with pytest.raises(HTTPException) as exc:
        AdminService.assign_or_update_role(
            actor_admin_id="uid-admin",
            actor_role="admin",
            payload=AssignRoleRequest(user_id="uid-user", role="owner"),
        )
    assert exc.value.status_code == 403


def test_assign_or_update_role_demotions_promotions_and_atomicity():
    """Vérifie promotion owner, rétrogradations owner->admin/support/analyst/user, dernier owner et rollback."""
    profiles = {
        "owner-1": {"email": "o1@sd-chat.ai", "full_name": "Owner 1", "role": "owner", "is_suspended": False},
        "owner-2": {"email": "o2@sd-chat.ai", "full_name": "Owner 2", "role": "owner", "is_suspended": False},
        "user-1": {"email": "u1@sd-chat.ai", "full_name": "User 1", "role": "user", "is_suspended": False},
    }
    admin_creds = {
        "owner-1": {"email": "o1@sd-chat.ai", "is_super_admin": True},
        "owner-2": {"email": "o2@sd-chat.ai", "is_super_admin": True},
    }
    fake_connect, state = _make_fake_db(profiles, admin_creds)

    with patch("app.database.connection.db_manager.connect", side_effect=fake_connect):
        # 1. Rétrogradation owner-2 -> admin : doit retirer is_super_admin=False
        res = AdminService.assign_or_update_role(
            actor_admin_id="owner-1",
            actor_role="owner",
            payload=AssignRoleRequest(user_id="owner-2", role="admin", comment="rétrogradation admin"),
        )
        assert res.previous_role == "owner"
        assert res.new_role == "admin"
        assert profiles["owner-2"]["role"] == "admin"
        assert admin_creds["owner-2"]["is_super_admin"] is False

        # Vérifier côté API que owner-2 n'est plus élevé en owner
        o2_tok = create_admin_access_token("owner-2", "o2@sd-chat.ai", role="admin")
        me_o2 = client.get("/api/v1/admin/auth/me", headers={"Authorization": f"Bearer {o2_tok}"})
        assert me_o2.status_code == 200
        assert me_o2.json()["role"] == "admin"
        assert client.post(
            "/api/v1/admin/team/role",
            json={"user_id": "user-1", "role": "owner"},
            headers={"Authorization": f"Bearer {o2_tok}"},
        ).status_code == 403

        # 2. Promotion user-1 -> owner puis rétrogradations vers support et analyst
        AdminService.assign_or_update_role(
            actor_admin_id="owner-1",
            actor_role="owner",
            payload=AssignRoleRequest(user_id="user-1", role="owner"),
        )
        assert profiles["user-1"]["role"] == "owner"
        assert admin_creds["user-1"]["is_super_admin"] is True

        AdminService.assign_or_update_role(
            actor_admin_id="owner-1",
            actor_role="owner",
            payload=AssignRoleRequest(user_id="user-1", role="support"),
        )
        assert profiles["user-1"]["role"] == "support"
        assert admin_creds["user-1"]["is_super_admin"] is False

        AdminService.assign_or_update_role(
            actor_admin_id="owner-1",
            actor_role="owner",
            payload=AssignRoleRequest(user_id="user-1", role="analyst"),
        )
        assert profiles["user-1"]["role"] == "analyst"
        assert admin_creds["user-1"]["is_super_admin"] is False

        # 3. Passage à user : suppression de admin_credentials
        AdminService.assign_or_update_role(
            actor_admin_id="owner-1",
            actor_role="owner",
            payload=AssignRoleRequest(user_id="user-1", role="user"),
        )
        assert profiles["user-1"]["role"] == "user"
        assert "user-1" not in admin_creds

        # 4. Protection auto-rétrogradation et dernier owner
        with pytest.raises(HTTPException) as self_exc:
            AdminService.assign_or_update_role(
                actor_admin_id="owner-1",
                actor_role="owner",
                payload=AssignRoleRequest(user_id="owner-1", role="admin"),
            )
        assert self_exc.value.status_code == 400

        # Promouvoir owner-2 pour tester le refus du dernier owner via un 2e acteur
        AdminService.assign_or_update_role(
            actor_admin_id="owner-1",
            actor_role="owner",
            payload=AssignRoleRequest(user_id="owner-2", role="owner"),
        )
        AdminService.assign_or_update_role(
            actor_admin_id="owner-2",
            actor_role="owner",
            payload=AssignRoleRequest(user_id="owner-1", role="admin"),
        )
        # Il ne reste qu'owner-2 : un tiers ne peut pas rétrograder le dernier owner
        # (via simulation directe si owner-2 tente sur un autre dernier owner)
        profiles["owner-2"]["role"] = "user"
        profiles["owner-1"]["role"] = "owner"
        with pytest.raises(HTTPException) as last_exc:
            AdminService.assign_or_update_role(
                actor_admin_id="owner-2",
                actor_role="owner",
                payload=AssignRoleRequest(user_id="owner-1", role="admin"),
            )
        assert last_exc.value.status_code == 400
        assert "dernier" in last_exc.value.detail.lower()

    # 5. Échec partiel lors de la mise à jour admin_credentials -> ROLLBACK atomique
    profiles["owner-2"]["role"] = "owner"
    admin_creds["owner-2"] = {"email": "o2@sd-chat.ai", "is_super_admin": True}
    failing_connect, fail_state = _make_fake_db(
        profiles, admin_creds, fail_on="UPDATE public.admin_credentials"
    )
    with patch("app.database.connection.db_manager.connect", side_effect=failing_connect):
        with pytest.raises(RuntimeError):
            AdminService.assign_or_update_role(
                actor_admin_id="owner-1",
                actor_role="owner",
                payload=AssignRoleRequest(user_id="owner-2", role="admin"),
            )
    assert fail_state["rolled_back"] == 1
    assert fail_state["committed"] == 0
    assert profiles["owner-2"]["role"] == "owner"
    assert admin_creds["owner-2"]["is_super_admin"] is True


def test_ai_providers_masks_secrets():
    """Vérifie le masquage des clés API dans GET /api/v1/admin/ai/providers."""
    fake_secret = "AIzaSySecretKeyDoNotExpose998877"
    profiles = {
        "uid-analyst": {"email": "analyst@sd-chat.ai", "full_name": "Analyst", "role": "analyst", "is_suspended": False},
    }
    fake_connect, _ = _make_fake_db(profiles, {})

    with (
        patch("app.database.connection.db_manager.connect", side_effect=fake_connect),
        patch.object(settings, "gemini_api_key", fake_secret),
    ):
        providers = AdminService.get_ai_providers()
        assert len(providers) >= 1
        gemini = next(p for p in providers if p.provider_type == "gemini")
        assert fake_secret not in gemini.masked_api_key
        assert gemini.masked_api_key == "AIza...8877"

        analyst_tok = create_admin_access_token("uid-analyst", "analyst@sd-chat.ai", role="analyst")
        resp = client.get("/api/v1/admin/ai/providers", headers={"Authorization": f"Bearer {analyst_tok}"})
        assert resp.status_code == 200
        assert fake_secret not in resp.text
        assert "AIza...8877" in resp.text


def test_bearer_and_web_cookie_csrf_compatibility(patched_admin_env):
    """Vérifie la parité Bearer et cookie Web + CSRF avec le contrôle RBAC."""
    admin_tok = create_admin_access_token("uid-admin", "admin@sd-chat.ai", role="admin")
    support_tok = create_admin_access_token("uid-support", "support@sd-chat.ai", role="support")
    payload = {"key": "maintenance_mode", "value": {"enabled": False}}

    # 1. Cookie Web sans X-CSRF-Token -> bloqué par CSRFMiddleware (403)
    client.cookies.set(SESSION_COOKIE_NAME, admin_tok)
    try:
        resp_no_csrf = client.patch(
            "/api/v1/admin/settings",
            json=payload,
            headers={"Origin": "http://localhost:3000"},
        )
        assert resp_no_csrf.status_code == 403
        assert "csrf" in resp_no_csrf.json().get("detail", "").lower()

        # 2. Cookie Web + CSRF valide pour admin -> 200
        csrf_admin = generate_csrf_token(admin_tok)
        client.cookies.set(CSRF_COOKIE_NAME, csrf_admin)
        resp_ok = client.patch(
            "/api/v1/admin/settings",
            json=payload,
            headers={"Origin": "http://localhost:3000", CSRF_HEADER_NAME: csrf_admin},
        )
        assert resp_ok.status_code == 200

        # 3. Cookie Web + CSRF valide pour support -> passe CSRF mais bloqué par RBAC (403)
        client.cookies.set(SESSION_COOKIE_NAME, support_tok)
        csrf_support = generate_csrf_token(support_tok)
        client.cookies.set(CSRF_COOKIE_NAME, csrf_support)
        resp_rbac = client.patch(
            "/api/v1/admin/settings",
            json=payload,
            headers={"Origin": "http://localhost:3000", CSRF_HEADER_NAME: csrf_support},
        )
        assert resp_rbac.status_code == 403
        assert "privilèges insuffisants" in resp_rbac.json().get("detail", "").lower()
    finally:
        client.cookies.clear()

    # 4. Bearer Admin Console (sans cookie) -> RBAC appliqué directement
    assert client.patch(
        "/api/v1/admin/settings",
        json=payload,
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).status_code == 200
    assert client.patch(
        "/api/v1/admin/settings",
        json=payload,
        headers={"Authorization": f"Bearer {support_tok}"},
    ).status_code == 403



def test_assign_or_update_role_audit_failure_rolls_back_and_skips_cache_invalidation():
    """Option A : un échec d'INSERT dans log_audit(..., conn=conn) annule la tx et bloque l'invalidation du cache."""
    profiles = {
        "owner-1": {"email": "o1@sd-chat.ai", "full_name": "Owner 1", "role": "owner", "is_suspended": False},
        "owner-2": {"email": "o2@sd-chat.ai", "full_name": "Owner 2", "role": "owner", "is_suspended": False},
    }
    admin_creds = {
        "owner-1": {"email": "o1@sd-chat.ai", "is_super_admin": True},
        "owner-2": {"email": "o2@sd-chat.ai", "is_super_admin": True},
    }
    failing_connect, fail_state = _make_fake_db(
        profiles, admin_creds, fail_on="INSERT INTO public.admin_audit_logs"
    )

    with (
        patch("app.database.connection.db_manager.connect", side_effect=failing_connect),
        patch("app.services.admin_service.invalidate_user_profile_cache") as mock_invalidate,
    ):
        with pytest.raises(RuntimeError, match="admin_audit_logs"):
            AdminService.assign_or_update_role(
                actor_admin_id="owner-1",
                actor_role="owner",
                payload=AssignRoleRequest(user_id="owner-2", role="admin", comment="test audit fail"),
            )

    assert fail_state["rolled_back"] == 1
    assert fail_state["committed"] == 0
    assert profiles["owner-2"]["role"] == "owner"
    assert admin_creds["owner-2"]["is_super_admin"] is True
    mock_invalidate.assert_not_called()



def _make_lot1_db(fail_audit: bool = False):
    """Gestionnaire DatabaseConnectionManager réel avec connexion pg8000 simulée pour le Lot 1."""
    import pg8000.exceptions
    from app.database.connection import DatabaseConnectionManager

    mgr = DatabaseConnectionManager()
    created = []

    class _FakeLot1Conn:
        def __init__(self):
            self.commands = []
            self.closed = False

        def run(self, sql: str, **params):
            normalized = " ".join(sql.split())
            self.commands.append(normalized)
            if "INSERT INTO public.admin_audit_logs" in normalized and fail_audit:
                raise pg8000.exceptions.DatabaseError("audit insert failed")
            if "SELECT COUNT(*) FROM public.admin_credentials" in normalized:
                return [(0,)]
            if "SELECT id, email, tier FROM public.profiles WHERE id = :uid" in normalized:
                return [("u-1", "u1@sd-chat.ai", "free")]
            if "SELECT id, email FROM public.profiles WHERE id = :uid" in normalized:
                return [("u-1", "u1@sd-chat.ai")]
            if "SELECT id FROM public.subscriptions WHERE user_id = :uid LIMIT 1" in normalized:
                return []
            if "SELECT id, name FROM public.plans WHERE id = :pid" in normalized:
                return [("premium", "Premium")]
            return []

        def close(self):
            self.closed = True

    def _create():
        c = _FakeLot1Conn()
        created.append(c)
        return c

    mgr._create_connection = _create
    return mgr, created


@pytest.mark.parametrize(
    "case_name,caller,expect_cache_invalidation",
    [
        (
            "register_first_admin",
            lambda: AdminService.register_first_admin(
                email="founder@sd-chat.ai",
                password="StrongPassword123!",
                full_name="Founder",
                user_id="uid-founder",
            ),
            True,
        ),
        (
            "suspend_user",
            lambda: AdminService.suspend_user(
                admin_id="owner-1", user_id="u-1", duration_hours=24, reason="test suspend"
            ),
            True,
        ),
        (
            "block_user",
            lambda: AdminService.block_user(
                admin_id="owner-1", user_id="u-1", reason="violation grave"
            ),
            True,
        ),
        (
            "unblock_user",
            lambda: AdminService.unblock_user(admin_id="owner-1", user_id="u-1"),
            True,
        ),
        (
            "update_user_tier",
            lambda: AdminService.update_user_tier(
                admin_id="owner-1", user_id="u-1", tier="premium"
            ),
            True,
        ),
        (
            "update_setting",
            lambda: AdminService.update_setting(
                admin_id="owner-1", key="maintenance_mode", value={"enabled": False}
            ),
            False,
        ),
        (
            "update_plan",
            lambda: AdminService.update_plan(
                admin_id="owner-1", plan_id="premium", ai_queries_limit=500
            ),
            False,
        ),
    ],
)
def test_lot1_7_critical_operations_atomic_nominal_and_audit_failure(
    case_name, caller, expect_cache_invalidation
):
    """Vérifie l'atomicité nominale (1 connexion, audit avant COMMIT) et le ROLLBACK complet sur échec d'audit."""
    import pg8000.exceptions

    # 1. Cas nominal : 1 seule connexion, 1 seule insertion audit strictement avant COMMIT
    mgr_ok, created_ok = _make_lot1_db(fail_audit=False)
    with (
        patch("app.services.admin_service.db_manager", mgr_ok),
        patch("app.services.admin_service.invalidate_user_profile_cache") as mock_inv_ok,
        patch("app.services.admin_service.create_admin_access_token", return_value="jwt-ok") as mock_jwt_ok,
        patch("app.services.admin_service.os.path.exists", return_value=False),
        patch("app.database.supabase.supabase") as mock_supa,
    ):
        mock_supa.auth.sign_up.return_value = None
        result = caller()

    assert len(created_ok) == 1, f"{case_name}: doit utiliser exactement 1 connexion"
    sqls_ok = created_ok[0].commands
    audit_indices = [i for i, s in enumerate(sqls_ok) if "INSERT INTO public.admin_audit_logs" in s]
    commit_indices = [i for i, s in enumerate(sqls_ok) if s == "COMMIT"]
    assert len(audit_indices) == 1, f"{case_name}: doit insérer exactement 1 trace d'audit"
    assert len(commit_indices) == 1, f"{case_name}: doit exécuter exactement 1 COMMIT"
    assert audit_indices[0] < commit_indices[0], f"{case_name}: l'audit doit précéder le COMMIT"
    assert "ROLLBACK" not in sqls_ok
    if expect_cache_invalidation:
        mock_inv_ok.assert_called_once()
    if case_name == "register_first_admin":
        mock_jwt_ok.assert_called_once()
        assert result["access_token"] == "jwt-ok"
    else:
        assert result["success"] is True

    # 2. Échec d'insertion d'audit : ROLLBACK, aucun COMMIT, exception propagée, pas de cache/JWT
    mgr_fail, created_fail = _make_lot1_db(fail_audit=True)
    with (
        patch("app.services.admin_service.db_manager", mgr_fail),
        patch("app.services.admin_service.invalidate_user_profile_cache") as mock_inv_fail,
        patch("app.services.admin_service.create_admin_access_token", return_value="jwt-bad") as mock_jwt_fail,
    ):
        with pytest.raises(pg8000.exceptions.DatabaseError, match="audit insert failed"):
            caller()

    assert len(created_fail) == 1
    sqls_fail = created_fail[0].commands
    assert "COMMIT" not in sqls_fail
    assert "ROLLBACK" in sqls_fail
    assert created_fail[0].closed is True
    assert mgr_fail._conn is None
    assert mgr_fail._depth == 0
    mock_inv_fail.assert_not_called()
    if case_name == "register_first_admin":
        mock_jwt_fail.assert_not_called()
