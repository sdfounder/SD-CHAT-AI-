"""Tests hors-ligne Lot 2 : atomicité des 5 fonctions IncidentService et de AdminService.update_ai_alert_thresholds."""

import json
import threading
from unittest.mock import patch

import pg8000.exceptions
import pytest
from fastapi.testclient import TestClient

from app.core.security import create_admin_access_token
from app.database.connection import DatabaseConnectionManager
from app.main import app
from app.schemas.admin_schemas import AiObservabilityThresholds
from app.services.admin_service import AdminService
from app.services.incident_service import IncidentService

client = TestClient(app)


def _assert_lock_released(mgr: DatabaseConnectionManager) -> None:
    acquired = False

    def _try():
        nonlocal acquired
        acquired = mgr._lock.acquire(blocking=False)
        if acquired:
            mgr._lock.release()

    t = threading.Thread(target=_try)
    t.start()
    t.join(timeout=2)
    assert acquired is True


def _make_lot2_db(fail_audit: bool = False):
    """Gestionnaire DatabaseConnectionManager réel avec connexion pg8000 simulée pour le Lot 2."""
    mgr = DatabaseConnectionManager()
    created = []
    state = {
        "incident": {"id": "inc-1", "status": "open", "assigned_to": None, "cooldown_until": None, "notes": []},
        "thresholds": None,
        "audit_details": None,
    }

    class _FakeLot2Conn:
        def __init__(self):
            self.commands = []
            self.closed = False

        def run(self, sql: str, **params):
            normalized = " ".join(sql.split())
            self.commands.append((normalized, params))

            if "INSERT INTO public.admin_audit_logs" in normalized:
                if fail_audit:
                    raise pg8000.exceptions.DatabaseError("audit insert failed")
                state["audit_details"] = json.loads(params.get("det", "{}"))
                return []

            if "SELECT id, status, notes FROM public.operational_incidents WHERE id = :id" in normalized:
                inc = state["incident"]
                return [(inc["id"], inc["status"], list(inc["notes"]))]

            if "SELECT id, notes FROM public.operational_incidents WHERE id = :id" in normalized:
                inc = state["incident"]
                return [(inc["id"], list(inc["notes"]))]

            if "SELECT id FROM public.operational_incidents WHERE id = :id" in normalized:
                return [(state["incident"]["id"],)]

            if normalized.startswith("UPDATE public.operational_incidents SET is_acknowledged = true"):
                state["incident"]["status"] = "investigating"
                state["incident"]["notes"] = json.loads(params["notes"])
                return []

            if normalized.startswith("UPDATE public.operational_incidents SET status = 'resolved'"):
                state["incident"]["status"] = "resolved"
                state["incident"]["notes"] = json.loads(params["notes"])
                return []

            if normalized.startswith("UPDATE public.operational_incidents SET status = 'open'"):
                state["incident"]["status"] = "open"
                state["incident"]["notes"] = json.loads(params["notes"])
                return []

            if normalized.startswith("UPDATE public.operational_incidents SET assigned_to = :assigned_to"):
                state["incident"]["assigned_to"] = params["assigned_to"]
                return []

            if normalized.startswith("UPDATE public.operational_incidents SET status = 'silenced'"):
                state["incident"]["status"] = "silenced"
                state["incident"]["cooldown_until"] = params["cooldown_until"]
                state["incident"]["notes"] = json.loads(params["notes"])
                return []

            if "INSERT INTO public.system_settings" in normalized and "ai_observability_thresholds" in normalized:
                state["thresholds"] = json.loads(params["val"])
                return []

            return []

        def close(self):
            self.closed = True

    def _create():
        c = _FakeLot2Conn()
        created.append(c)
        return c

    mgr._create_connection = _create
    return mgr, created, state


@pytest.mark.parametrize(
    "case_name,patch_target,caller,expected_key,expected_val",
    [
        (
            "acknowledge_incident",
            "app.services.incident_service.db_manager",
            lambda: IncidentService.acknowledge_incident(
                incident_id="inc-1", admin_id="owner-1", admin_email="owner@sd-chat.ai"
            ),
            "status",
            "investigating",
        ),
        (
            "resolve_incident",
            "app.services.incident_service.db_manager",
            lambda: IncidentService.resolve_incident(
                incident_id="inc-1", comment="Correctif déployé", admin_id="owner-1", admin_email="owner@sd-chat.ai"
            ),
            "status",
            "resolved",
        ),
        (
            "reopen_incident",
            "app.services.incident_service.db_manager",
            lambda: IncidentService.reopen_incident(
                incident_id="inc-1", comment="Régression détectée", admin_id="owner-1", admin_email="owner@sd-chat.ai"
            ),
            "status",
            "open",
        ),
        (
            "assign_incident",
            "app.services.incident_service.db_manager",
            lambda: IncidentService.assign_incident(
                incident_id="inc-1", assigned_to="admin-2@sd-chat.ai", admin_id="owner-1", admin_email="owner@sd-chat.ai"
            ),
            "assigned_to",
            "admin-2@sd-chat.ai",
        ),
        (
            "silence_incident",
            "app.services.incident_service.db_manager",
            lambda: IncidentService.silence_incident(
                incident_id="inc-1", duration_minutes=60, reason="Maintenance planifiée", admin_id="owner-1", admin_email="owner@sd-chat.ai"
            ),
            "success",
            True,
        ),
        (
            "update_ai_alert_thresholds",
            "app.services.admin_service.db_manager",
            lambda: AdminService.update_ai_alert_thresholds(
                thresholds=AiObservabilityThresholds(
                    max_failure_rate_pct=12.5,
                    max_latency_ms=4500,
                    max_daily_cost_usd=25.0,
                    max_fallback_rate_pct=18.0,
                ),
                admin_id="owner-1",
            ),
            "max_failure_rate_pct",
            12.5,
        ),
    ],
)
def test_lot2_6_operations_atomic_nominal_and_audit_failure(
    case_name, patch_target, caller, expected_key, expected_val
):
    """Vérifie l'atomicité nominale (1 connexion, audit avant COMMIT) et le ROLLBACK sur échec d'audit."""
    # 1. Cas nominal
    mgr_ok, created_ok, state_ok = _make_lot2_db(fail_audit=False)
    with patch(patch_target, mgr_ok):
        res = caller()

    assert len(created_ok) == 1
    sqls_ok = [cmd for cmd, _ in created_ok[0].commands]
    audit_idx = [i for i, s in enumerate(sqls_ok) if "INSERT INTO public.admin_audit_logs" in s]
    commit_idx = [i for i, s in enumerate(sqls_ok) if s == "COMMIT"]
    assert len(audit_idx) == 1
    assert len(commit_idx) == 1
    assert audit_idx[0] < commit_idx[0]
    assert "ROLLBACK" not in sqls_ok
    assert mgr_ok._depth == 0
    _assert_lock_released(mgr_ok)

    if case_name == "update_ai_alert_thresholds":
        assert getattr(res, expected_key) == expected_val
        assert state_ok["thresholds"] is not None
        assert state_ok["thresholds"]["max_failure_rate_pct"] == 12.5
        assert state_ok["audit_details"] == state_ok["thresholds"]
    else:
        assert res[expected_key] == expected_val

    # 2. Échec d'insertion d'audit -> ROLLBACK, aucun COMMIT, exception propagée
    mgr_fail, created_fail, _ = _make_lot2_db(fail_audit=True)
    with patch(patch_target, mgr_fail):
        with pytest.raises(pg8000.exceptions.DatabaseError, match="audit insert failed"):
            caller()

    assert len(created_fail) == 1
    sqls_fail = [cmd for cmd, _ in created_fail[0].commands]
    assert "COMMIT" not in sqls_fail
    assert "ROLLBACK" in sqls_fail
    assert created_fail[0].closed is True
    assert mgr_fail._conn is None
    assert mgr_fail._depth == 0
    _assert_lock_released(mgr_fail)


def test_incident_lifecycle_transitions_and_silence_atomicity():
    """Régression : cycle de vie complet acknowledge -> resolve -> reopen -> assign -> silence."""
    mgr, created, state = _make_lot2_db(fail_audit=False)
    with patch("app.services.incident_service.db_manager", mgr):
        r1 = IncidentService.acknowledge_incident("inc-1", "owner-1", "owner@sd-chat.ai")
        assert r1["status"] == "investigating"
        assert state["incident"]["status"] == "investigating"

        r2 = IncidentService.resolve_incident("inc-1", "Résolu", "owner-1", "owner@sd-chat.ai")
        assert r2["status"] == "resolved"
        assert state["incident"]["status"] == "resolved"

        r3 = IncidentService.reopen_incident("inc-1", "Réouvert", "owner-1", "owner@sd-chat.ai")
        assert r3["status"] == "open"
        assert state["incident"]["status"] == "open"

        r4 = IncidentService.assign_incident("inc-1", "ops@sd-chat.ai", "owner-1", "owner@sd-chat.ai")
        assert r4["assigned_to"] == "ops@sd-chat.ai"
        assert state["incident"]["assigned_to"] == "ops@sd-chat.ai"

        r5 = IncidentService.silence_incident("inc-1", 30, "Fenêtre maintenance", "owner-1", "owner@sd-chat.ai")
        assert r5["success"] is True
        assert state["incident"]["status"] == "silenced"
        assert state["incident"]["cooldown_until"] is not None

    # La connexion saine est réutilisée (5 transactions séquentielles sur 1 connexion)
    assert len(created) == 1
    sqls = [cmd for cmd, _ in created[0].commands]
    assert sqls.count("COMMIT") == 5
    assert sqls.count("ROLLBACK") == 0


def test_incident_routes_rbac_enforcement():
    """Régression RBAC : les 5 routes d'incidents n'autorisent que owner et admin."""
    from contextlib import contextmanager

    profiles = {
        "uid-owner": ("owner", False, True),
        "uid-admin": ("admin", False, False),
        "uid-support": ("support", False, None),
        "uid-analyst": ("analyst", False, None),
        "uid-user": ("user", False, None),
    }

    class _RbacConn:
        def run(self, sql: str, **params):
            if "FROM public.profiles p LEFT JOIN public.admin_credentials c" in " ".join(sql.split()):
                row = profiles.get(params["uid"])
                return [row] if row else []
            return []

    @contextmanager
    def _fake_connect():
        yield _RbacConn()

    routes = [
        ("POST", "/api/v1/admin/incidents/inc-1/acknowledge", None),
        ("POST", "/api/v1/admin/incidents/inc-1/resolve", {"comment": "Incident résolu après vérification"}),
        ("POST", "/api/v1/admin/incidents/inc-1/reopen", {"comment": "Réouverture suite à nouvelle alerte"}),
        ("POST", "/api/v1/admin/incidents/inc-1/assign", {"assigned_to": "admin@sd-chat.ai"}),
        ("POST", "/api/v1/admin/incidents/inc-1/silence", {"duration_minutes": 15, "reason": "test"}),
    ]

    tokens = {
        role: create_admin_access_token(f"uid-{role}", f"{role}@sd-chat.ai", role=role)
        for role in ("owner", "admin", "support", "analyst", "user")
    }

    with (
        patch("app.database.connection.db_manager.connect", side_effect=_fake_connect),
        patch("app.services.incident_service.IncidentService.acknowledge_incident", return_value={"ok": True}),
        patch("app.services.incident_service.IncidentService.resolve_incident", return_value={"ok": True}),
        patch("app.services.incident_service.IncidentService.reopen_incident", return_value={"ok": True}),
        patch("app.services.incident_service.IncidentService.assign_incident", return_value={"ok": True}),
        patch("app.services.incident_service.IncidentService.silence_incident", return_value={"ok": True}),
    ):
        for method, path, body in routes:
            assert client.request(method, path, json=body).status_code == 401
            for role in ("user", "analyst", "support"):
                r = client.request(method, path, json=body, headers={"Authorization": f"Bearer {tokens[role]}"})
                assert r.status_code == 403, f"{path} pour {role} -> {r.status_code}"
            for role in ("admin", "owner"):
                r = client.request(method, path, json=body, headers={"Authorization": f"Bearer {tokens[role]}"})
                assert r.status_code == 200, f"{path} pour {role} -> {r.status_code}"
