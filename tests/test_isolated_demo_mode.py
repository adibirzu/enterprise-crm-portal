import re
from pathlib import Path
from unittest.mock import Mock

import pytest

from server.config import Config


@pytest.mark.parametrize(
    ("value", "enabled"),
    [(None, False), ("false", False), ("", False), ("yes", False),
     ("1", False), (" true ", False), ("true", True), ("TrUe", True)],
)
def test_demo_mode_requires_explicit_true(monkeypatch, value, enabled):
    if value is None:
        monkeypatch.delenv("ISOLATED_DEMO_MODE", raising=False)
    else:
        monkeypatch.setenv("ISOLATED_DEMO_MODE", value)

    assert Config().isolated_demo_mode is enabled


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/customers"), ("GET", "/api/customers/1/"),
    ("POST", "/api/customers"), ("PUT", "/api/customers/1"),
    ("GET", "/api/keys/validate"), ("GET", "/api/keys/list"),
    ("POST", "/api/keys/generate"), ("POST", "/api/files/upload"),
    ("GET", "/api/files/download"), ("POST", "/api/files/parse-xml"),
    ("POST", "/api/files/import-url"), ("GET", "/api/tickets"),
    ("POST", "/api/tickets"), ("GET", "/api/tickets/redirect"),
    ("GET", "/api/campaigns"), ("GET", "/api/campaigns/1"),
    ("POST", "/api/campaigns"), ("GET", "/api/campaigns/1/leads"),
    ("POST", "/api/campaigns/1/leads"), ("PATCH", "/api/campaigns/1/leads/1"),
    ("GET", "/api/reports"), ("POST", "/api/reports"),
    ("POST", "/api/reports/execute"), ("POST", "/api/reports/import"),
    ("GET", "/api/reports/export"), ("GET", "/api/analytics/geo"),
    ("POST", "/api/shipping"), ("PATCH", "/api/shipping/1/status"),
    ("GET", "/api/invoices"), ("GET", "/api/invoices/1"),
    ("GET", "/api/invoices/1/pdf"), ("POST", "/api/invoices/1/pay"),
    ("GET", "/api/simulate/status"), ("POST", "/api/simulate/configure"),
    ("POST", "/api/simulate/drone-shop/status"), ("GET", "/settings"),
    ("POST", "/api/admin/chaos/apply"), ("GET", "/admin/chaos"),
])
def test_default_denies_demo_requests_before_session_lookup(crm_client, monkeypatch, method, path):
    from server.modules import auth

    lookup = Mock(return_value=None)
    monkeypatch.setattr(auth, "get_current_user", lookup)

    response = crm_client.request(method, path, headers={"x-session-id": "synthetic-session"})

    assert response.status_code == 404
    assert response.json() == {"error": "Demo route disabled", "code": "isolated_demo_disabled"}
    lookup.assert_not_called()


@pytest.mark.parametrize(("value", "expected"), [(None, 404), ("false", 404), ("true", 200)])
def test_demo_status_by_setting(crm_client, monkeypatch, value, expected):
    from server.middleware import session_gate
    from server.modules import auth

    if value is None:
        monkeypatch.delenv("ISOLATED_DEMO_MODE", raising=False)
    else:
        monkeypatch.setenv("ISOLATED_DEMO_MODE", value)
    monkeypatch.setattr(session_gate, "cfg", Config())
    monkeypatch.setattr(auth, "get_current_user", lambda request: {"id": 1})

    assert crm_client.get("/api/simulate/status").status_code == expected


def test_enabled_demo_still_requires_a_session(crm_client, monkeypatch):
    from server.middleware import session_gate
    from server.modules import auth

    monkeypatch.setenv("ISOLATED_DEMO_MODE", "TrUe")
    monkeypatch.setattr(session_gate, "cfg", Config())
    monkeypatch.setattr(auth, "get_current_user", lambda request: None)

    assert crm_client.get("/api/simulate/status").status_code == 401


@pytest.mark.parametrize("value", [None, "false", "true"])
def test_liveness_is_clean_with_simulated_faults(crm_client, monkeypatch, value):
    from server.middleware import chaos
    from server.modules import simulation

    if value is None:
        monkeypatch.delenv("ISOLATED_DEMO_MODE", raising=False)
    else:
        monkeypatch.setenv("ISOLATED_DEMO_MODE", value)
    monkeypatch.setattr(chaos, "cfg", Config())
    # Fault injection must stay outside the liveness paths in both modes.
    monkeypatch.setattr(simulation, "get_sim_state", lambda: {"error_rate": 1})
    for path in ("/health", "/api/health"):
        response = crm_client.get(path, params={"region": "synthetic"})
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"status", "service", "build"}
        assert set(body["build"]) == {"source_commit", "version"}
        assert body["status"] == "ok"
        assert "x-served-region" not in response.headers


def test_dockerfiles_enforce_https_for_apt_and_readable_nonroot_runtime():
    root = Path(__file__).resolve().parents[1]
    dockerfiles = [
        path for path in root.rglob("Dockerfile*")
        if not {".git", ".venv", "venv"}.intersection(path.relative_to(root).parts)
    ]
    assert dockerfiles
    for path in dockerfiles:
        stages = re.split(r"^FROM ", path.read_text(), flags=re.MULTILINE)[1:]
        assert stages
        for stage in stages:
            if "apt-get update" in stage:
                setup = stage.split("apt-get update", 1)[0]
                assert "/etc/apt/sources.list" in setup
                assert "https://" in setup

        runtime = stages[-1]
        before_user, user = runtime.rsplit("\nUSER ", 1)
        assert user.splitlines()[0] == "10001:10001"
        assert before_user.rfind("COPY ") < before_user.index("chmod -R a+rX /app")
