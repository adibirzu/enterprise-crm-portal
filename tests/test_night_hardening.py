import asyncio
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient


def test_ready_hides_configuration_and_reports_database_failure(crm_client, monkeypatch):
    import server.main as main

    @asynccontextmanager
    async def broken_db():
        raise RuntimeError("private diagnostic")
        yield

    monkeypatch.setattr(main, "get_db", broken_db)
    response = crm_client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"ready": False, "database": "disconnected"}


def test_global_error_redacted(crm_client):
    from starlette.requests import Request
    from server.main import global_exception_handler

    request = Request({"type": "http", "method": "GET", "path": "/test", "headers": [], "state": {"correlation_id": "test-id"}})
    response = asyncio.run(global_exception_handler(request, RuntimeError("private diagnostic")))
    assert response.status_code == 500
    assert b"private diagnostic" not in response.body
    assert b"test-id" in response.body


@pytest.mark.parametrize("path,payload", [
    ("/api/files/parse-xml", b"<broken"),
    ("/api/files/import-url", None),
    ("/api/reports/execute", None),
])
def test_handler_errors_are_redacted(isolated_demo_client, monkeypatch, path, payload):
    from server.modules import auth, files, reports

    monkeypatch.setattr(auth, "get_current_user", lambda request: {"id": 1})
    monkeypatch.setattr(files.httpx, "get", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("private diagnostic")))

    @asynccontextmanager
    async def broken_db():
        yield SimpleNamespace(execute=AsyncMock(side_effect=RuntimeError("private diagnostic")))

    monkeypatch.setattr(reports, "get_db", broken_db)
    client = TestClient(isolated_demo_client.app, raise_server_exceptions=False)
    if path == "/api/reports/execute":
        response = client.post(path, json={"query": "SELECT COUNT(*) AS total FROM orders"})
        assert response.status_code == 500
    elif payload:
        response = client.post(path, content=payload)
    else:
        response = client.post(path, json={"url": "example"})
    assert response.status_code >= 400
    assert "private diagnostic" not in response.text
    assert "Traceback" not in response.text
    assert response.json()["correlation_id"]


def test_missing_download_does_not_expose_local_path(isolated_demo_client, monkeypatch):
    from server.modules import auth
    monkeypatch.setattr(auth, "get_current_user", lambda request: {"id": 1})
    response = isolated_demo_client.get("/api/files/download", params={"path": "missing-file"})
    assert response.status_code == 404
    assert response.json()["error"] == "File not found"
    assert "path" not in response.json()


def test_timed_out_lookup_retains_capacity_until_worker_finishes(monkeypatch):
    from server.main import app
    from server.middleware import session_gate
    from server.modules import auth

    started, release = threading.Event(), threading.Event()
    calls = []

    def lookup(request):
        calls.append(1)
        started.set()
        release.wait(3)
        return None

    monkeypatch.setattr(auth, "get_current_user", lookup)
    monkeypatch.setattr(session_gate, "_AUTH_LOOKUP_TIMEOUT_S", 0.05)

    async def exercise():
        monkeypatch.setattr(session_gate, "_auth_inflight", asyncio.Semaphore(1))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            first = await client.get("/api/products")
            assert started.is_set() and first.status_code == 503
            second = await client.get("/api/products")
            assert second.status_code == 503 and second.json()["reason"] == "auth_saturated"
            assert len(calls) == 1
            release.set()
            await asyncio.sleep(0.1)
            third = await client.get("/api/products")
            assert third.status_code == 401 and len(calls) == 2

    try:
        asyncio.run(exercise())
    finally:
        release.set()


def test_build_version_precedence(monkeypatch):
    from server.config import Config

    monkeypatch.setenv("BUILD_VERSION", "build-example")
    monkeypatch.setenv("APP_VERSION", "app-example")
    assert Config().build_version == "build-example"
    monkeypatch.delenv("BUILD_VERSION")
    assert Config().build_version == "app-example"


def test_ci_and_identity_contract():
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.load((root / ".github/workflows/security-gates.yml").read_text(), Loader=yaml.BaseLoader)
    assert "paths" not in (workflow["on"]["pull_request"] or {})
    steps = [step for job in workflow["jobs"].values() for step in job.get("steps", [])]
    commands = [step.get("run", "") for step in steps]
    assert any("pip-audit" in c and "||" not in c for c in commands)
    assert any(c.strip() == "npm ci" for c in commands)
    assert any("pytest" in c and "test_k8s_security_contract.py" not in c for c in commands)
    unit = workflow["jobs"]["unit-tests"]
    assert unit["runs-on"].startswith("macos-")
    assert any("gitleaks" in step.get("run", "") for step in unit["steps"])
    assert (root / ".github/dependabot.yml").is_file()
    env = (root / ".env.example").read_text()
    for name in ("BUILD_VERSION", "SOURCE_COMMIT", "SERVICE_INSTANCE_ID", "HOSTNAME", "C22_SKP_URL", "DRONE_SHOP_INTERNAL_KEY", "MUSHOP_CLOUDNATIVE_URL", "OCTO_APM_CLOUDNATIVE_URL"):
        assert name in env
