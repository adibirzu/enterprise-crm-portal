"""Authenticated sidebar and module contracts against synthetic local data."""
import base64
import re
from dataclasses import replace
from datetime import datetime

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from server import database as db, order_sync
from server.modules import auth, integrations, observability_dashboard


@pytest.fixture
def sidebar_client(isolated_demo_client, monkeypatch, tmp_path):
    from server.middleware import session_gate
    from server.modules import files, simulation

    storage = tmp_path / "uploads"
    storage.mkdir()
    monkeypatch.setattr(files, "UPLOAD_DIR", str(storage))
    monkeypatch.setattr(auth, "get_current_user", lambda request: {
        "user_id": 1, "username": "reviewer", "role": request.cookies["session_id"],
    } if request.cookies.get("session_id") in {"admin", "viewer"} else None)
    isolated_demo_client.cookies.set("session_id", "admin")
    engine = create_engine(f"sqlite:///{tmp_path / 'sidebar.sqlite'}")
    db.Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            db.Customer(id=7, name="Sample customer", email="customer@example.invalid"),
            db.Shop(id=1, name="Sample store", slug="sample", region="test",
                    storefront_url="https://store.example.invalid", crm_base_url="https://crm.example.invalid"),
            db.Product(id=1, shop_id=1, name="Sample product", sku="SAMPLE", price=10),
            db.Order(id=1, customer_id=7, total=10),
            db.Invoice(id=1, order_id=1, invoice_number="SAMPLE-1", amount=10),
            db.SupportTicket(id=1, customer_id=7, subject="Sample ticket"),
            db.Campaign(id=7, name="Sample campaign"),
            db.Lead(campaign_id=7, email="lead@example.invalid"),
            db.Shipment(id=1, order_id=1, destination_region="test", tracking_number="SAMPLE-1"),
            db.Warehouse(name="Sample warehouse", region="test"),
            db.Report(id=1, name="Sample report", report_type="summary", created_at=datetime(2026, 1, 1)),
            db.User(id=1, username="reviewer", email="user@example.invalid", password_hash="fixture", role="admin"),
            db.UserSession(session_id="admin", user_id=1, username="reviewer", role="admin"),
        ])
        session.commit()

    class LocalSession:
        bind = engine

        async def __aenter__(self):
            self.session = Session(engine, expire_on_commit=False)
            return self

        async def __aexit__(self, *_):
            self.session.close()

        async def execute(self, statement, params=None):
            # CRM text queries use ANSI pagination, which SQLite spells differently.
            if hasattr(statement, "text"):
                sql = re.sub(r"OFFSET (\S+) ROWS FETCH NEXT (\S+) ROWS ONLY",
                             r"LIMIT \2 OFFSET \1", statement.text, flags=re.I)
                statement = text(sql)
            return self.session.execute(statement, params)

        def add(self, item):
            self.session.add(item)

        async def flush(self):
            self.session.flush()

        async def commit(self):
            self.session.commit()

        async def rollback(self):
            self.session.rollback()

        async def scalar(self, statement):
            return self.session.scalar(statement)

    monkeypatch.setattr(db, "async_session_factory", LocalSession)
    monkeypatch.setattr(order_sync, "async_session_factory", LocalSession)
    monkeypatch.setattr(observability_dashboard, "async_session_factory", LocalSession)
    monkeypatch.setattr(simulation, "async_session_factory", LocalSession)
    monkeypatch.setattr(observability_dashboard, "HEALTH_CHECK_SQL", "SELECT 1")
    monkeypatch.setattr(integrations, "_configured_dependencies", lambda: [])
    monkeypatch.setattr(integrations, "cfg", replace(integrations.cfg, control_plane_url=""))
    yield isolated_demo_client, storage, session_gate
    engine.dispose()


@pytest.mark.parametrize(("page", "key", "sources"), [
    ("/", "dashboard", [("/api/dashboard/summary", "recent_orders"), ("/api/integrations/status", "correlation")]),
    ("/customers", "customers", [("/api/customers", "customers")]),
    ("/orders", "orders", [("/api/orders", "orders"), ("/api/orders/security/summary", "total_orders")]),
    ("/products", "products", [("/api/products", "products"), ("/api/shops", "shops")]),
    ("/catalog", "catalog", [("/api/shops", "shops"), ("/api/products", "products")]),
    ("/invoices", "invoices", [("/api/invoices", "invoices")]),
    ("/tickets", "tickets", [("/api/tickets", "tickets")]),
    ("/campaigns", "campaigns", [("/api/campaigns", "campaigns")]),
    ("/shipping", "shipping", [("/api/shipping", "shipments")]),
    ("/analytics", "analytics", [("/api/analytics/revenue-by-region", "regions")]),
    ("/integrations", "integrations", [("/api/integrations/topology", "correlation"),
                                      ("/api/modules", "modules"), ("/api/integrations/console/config", "available")]),
    ("/observability", "observability", [("/api/observability/360", "app_health")]),
    ("/reports", "reports", [("/api/reports", "reports")]),
    ("/files", "files", [("/api/files", "files")]),
    ("/admin", "admin", [("/api/admin/users", "users")]),
    ("/settings", "simulation", [("/api/simulate/status", "simulation")]),
    ("/warehouses", None, [("/api/shipping/warehouses", "warehouses")]),
    ("/leads", None, [("/api/campaigns/leads", "leads")]),
])
def test_sidebar_destination_and_data(sidebar_client, page, key, sources):
    client, storage, _ = sidebar_client
    (storage / "Sample checklist.txt").write_text("Sample document")
    response = client.get(page)
    assert response.status_code == 200
    if key:
        link = re.search(fr'<a [^>]*data-journey="nav_{key}"[^>]*>', response.text)
        assert link and 'aria-current="page"' in link[0]
    for endpoint, field in sources:
        assert endpoint in response.text
        result = client.get(endpoint)
        assert result.status_code == 200, (endpoint, result.text)
        value = result.json()[field]
        assert value or isinstance(value, bool), endpoint
        if field == "app_health":
            assert value["entities"]["customers"] == 1


def test_customer_names_with_apostrophes_round_trip(sidebar_client):
    client, _, _ = sidebar_client
    change = client.put("/api/customers/7", json={"name": "O'Connor"})
    assert change.status_code == 200
    result = client.get("/api/customers", params={"search": "O'Connor"})
    assert [row["name"] for row in result.json()["customers"]] == ["O'Connor"]


def test_report_execution_accepts_only_registered_queries(sidebar_client):
    client, _, _ = sidebar_client
    unknown = client.post("/api/reports/execute", json={"query": "SELECT 1"})
    assert unknown.status_code == 400
    result = client.post(
        "/api/reports/execute", json={"query": "SELECT COUNT(*) AS total FROM orders"}
    )
    assert result.json() == {"data": [{"total": 1}], "row_count": 1}


def test_report_import_accepts_only_base64_json_objects(sidebar_client):
    client, _, _ = sidebar_client
    encoded = base64.b64encode(b'{"name":"Sample report"}').decode()
    result = client.post("/api/reports/import", json={"data": encoded})
    assert result.json() == {"status": "imported", "config": "{'name': 'Sample report'}"}
    for data in ("invalid!", base64.b64encode(b"[]").decode()):
        assert client.post("/api/reports/import", json={"data": data}).status_code == 400


def test_invoice_preview_keeps_template_label_as_text(sidebar_client):
    client, _, _ = sidebar_client
    label = "{{ 2 + 3 }}"
    response = client.get("/api/invoices/1/pdf", params={"template": label})
    assert response.json()["preview"] == f"Invoice #1 - Template: {label}"


def test_demo_api_keys_do_not_repeat_for_the_same_request(sidebar_client, monkeypatch):
    from server.modules import api_keys

    client, _, _ = sidebar_client
    monkeypatch.setattr(api_keys, "_api_keys", {})
    monkeypatch.setattr(api_keys.time, "time", lambda: 1700000000)
    keys = [client.post("/api/keys/generate", json={"username": "sample"}).json()["api_key"]
            for _ in range(2)]
    assert keys[0] != keys[1]
    for key in keys:
        assert client.get("/api/keys/validate", headers={"x-api-key": key}).json()["valid"]


def test_file_list_upload_and_search(sidebar_client):
    client, storage, _ = sidebar_client
    assert client.get("/api/files").json() == {"files": [], "total": 0}
    upload = {"file": ("Checklist.txt", b"verify invoice", "text/plain")}
    response = client.post("/api/files", files=upload)
    assert response.status_code == 201
    assert client.post("/api/files", files=upload).status_code == 409
    (storage / "directory").mkdir()
    (storage / "Legacy.txt").write_text("legacy local document")
    (storage / "link.txt").symlink_to(storage / "Legacy.txt")
    listing = client.get("/api/files", params={"search": " CHECK "}).json()
    assert listing["total"] == 1
    entry, = listing["files"]
    assert entry == {
        "filename": "Checklist.txt", "size": 14, "type": "text/plain",
        "created_at": entry["created_at"],
    }
    assert datetime.fromisoformat(entry["created_at"]).utcoffset().total_seconds() == 0
    assert [item["filename"] for item in client.get("/api/files").json()["files"]] == ["Checklist.txt", "Legacy.txt"]
    assert client.get("/api/files", params={"search": "missing"}).json() == {"files": [], "total": 0}


def test_sidebar_matches_permissions(sidebar_client, monkeypatch):
    client, _, gate = sidebar_client
    client.cookies.set("session_id", "viewer")
    monkeypatch.setattr(gate, "cfg", replace(gate.cfg, isolated_demo_mode=False))
    home = client.get("/").text
    for key in ("customers", "invoices", "tickets", "campaigns", "reports", "simulation", "admin"):
        assert f'data-journey="nav_{key}"' not in home
    assert 'data-journey="nav_files"' in home
    assert client.get("/api/files").status_code == 200
    assert client.get("/api/admin/users").status_code == 403
    client.cookies.clear()
    assert client.get("/api/files").status_code == 401
    assert client.post("/api/files", files={"file": ("a.txt", b"a")}).status_code == 401
    assert client.get("/api/dashboard/summary").status_code == 401


def test_file_list_links_to_upload_form(sidebar_client):
    client, _, _ = sidebar_client
    response = client.get("/files")
    assert re.search(r'<input[^>]+type="file"[^>]+name="file"', response.text)
    assert 'id="file-upload-status"' in response.text


def test_files_follow_requests_across_replicas(sidebar_client, monkeypatch, tmp_path):
    from server.modules import files

    client, _, gate = sidebar_client
    monkeypatch.setattr(gate, "cfg", replace(gate.cfg, isolated_demo_mode=False))
    upload = {"file": ("Across replicas.txt", b"sample document", "text/plain")}
    created = client.post("/api/files", files=upload)
    assert created.status_code == 201

    monkeypatch.setattr(files, "UPLOAD_DIR", str(tmp_path / "another-replica"))
    assert client.get("/files").status_code == 200
    assert client.get("/api/files", params={"search": "replicas"}).json() == {
        "files": [created.json()], "total": 1,
    }
    assert client.post("/api/files", files=upload).status_code == 409


def test_file_upload_accepts_document_extensions(sidebar_client):
    client, storage, _ = sidebar_client
    response = client.post("/api/files", files={"file": ("unknown.bin", b"sample")})
    assert response.status_code == 415
    assert list(storage.iterdir()) == []
    assert client.post("/api/files", files={"file": ("../escape.txt", b"x")}).status_code == 400
    assert client.post("/api/files", files={"file": (".hidden.txt", b"x")}).status_code == 400
    oversized = client.post("/api/files", files={"file": ("huge.txt", b"a" * (10 * 1024 * 1024 + 1))})
    assert oversized.status_code == 413


def test_dashboard_and_orders_report_load_errors(sidebar_client):
    client, _, _ = sidebar_client
    for page, marker in (("/", "dashboard-error"), ("/orders", "orders-error"),
                         ("/integrations", "topology-error"), ("/observability", "monitoring-error")):
        response = client.get(page)
        assert f'id="{marker}" role="alert"' in response.text


def test_simulation_populates_both_selects(sidebar_client):
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for the rendered simulation script")
    client, _, _ = sidebar_client
    source = next(script for script in re.findall(r"<script[^>]*>(.*?)</script>", client.get("/settings").text, re.S)
                  if "async function loadDropdowns()" in script)
    payload = {
        "/api/customers": client.get("/api/customers").json(),
        "/api/products": client.get("/api/products").json(),
    }
    script = """
        const vm = require('node:vm');
        const {source, helpers, payload} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
        const options = {};
        const context = vm.createContext({
            window: { addEventListener() {}, fetch: async url => new Response(JSON.stringify(payload[url])) },
            document: {
                addEventListener() {},
                getElementById(id) {
                    return (options[id] ??= { innerHTML: '', append(option) { this.innerHTML += option.textContent; } });
                },
                createElement() { return {}; },
            },
        });
        (async () => {
            vm.runInContext(helpers, context);
            vm.runInContext(source, context);
            await vm.runInContext('loadDropdowns()', context);
            process.stdout.write(JSON.stringify(options));
        })();
    """
    result = subprocess.run([node, "-e", script], input=json.dumps({
                                "source": source, "payload": payload,
                                "helpers": client.get("/static/js/app.js").text,
                            }),
                            capture_output=True, text=True, timeout=5, check=True)
    selects = json.loads(result.stdout)
    assert "Sample customer" in selects["go-customer"]["innerHTML"]
    assert "Sample product" in selects["go-product"]["innerHTML"]


@pytest.mark.parametrize(("action", "payload", "id_field"), [
    ("generate-orders", {"count": 1, "max_quantity": 1}, "order_ids"),
    ("generate-backlog", {"count": 1}, "order_ids"),
    ("high-value-order", {}, "order_id"),
    ("add-customer", {}, "customer_id"),
    ("create-customer", {"company_name": "Sample", "contact_name": "Sample Contact",
                         "email": "new@example.invalid"}, "customer_id"),
])
def test_simulation_can_create_records(sidebar_client, action, payload, id_field):
    client, _, _ = sidebar_client
    response = client.post(f"/api/simulate/{action}", json=payload)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "completed"
    record_id = result[id_field][0] if id_field == "order_ids" else result[id_field]
    endpoint = "customers" if id_field == "customer_id" else "orders"
    assert client.get(f"/api/{endpoint}/{record_id}").status_code == 200


def test_campaign_form_dates_round_trip(sidebar_client):
    client, _, _ = sidebar_client
    response = client.post("/api/campaigns", json={"name": "Spring launch", "start_date": "2026-03-01"})
    assert response.status_code == 200
    campaign = client.get(f"/api/campaigns/{response.json()['campaign_id']}").json()["campaign"]
    assert campaign["start_date"].startswith("2026-03-01")
    response = client.post("/api/campaigns", json={"name": "Invalid dates", "start_date": "this weekend"})
    assert response.status_code == 422
