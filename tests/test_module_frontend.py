import json
import re
import shutil
import subprocess
from dataclasses import replace

import pytest

from server.modules import auth


BROWSER_HARNESS = """
const fs = require('node:fs');
const vm = require('node:vm');
const { script, responses } = JSON.parse(fs.readFileSync(0, 'utf8'));
const elements = new Map();
const document = {
    createElement() {
        return { innerHTML: '', textContent: '', hidden: true, style: {},
            addEventListener() {}, appendChild() {}, setAttribute() {} };
    },
    getElementById(id) {
        if (!elements.has(id)) elements.set(id, this.createElement());
        return elements.get(id);
    },
};
const browser = vm.createContext({
    document,
    _fetch: async () => {
        const [status, body] = responses.shift();
        return new Response(body, { status });
    },
});
const snapshots = [];
async function capture(load) {
    await load;
    await new Promise(resolve => setImmediate(resolve));
    const banner = document.getElementById('load-error');
    snapshots.push({
        message: banner.textContent,
        bannerHtml: banner.innerHTML,
        hidden: banner.hidden,
        stats: document.getElementById('stats-section').innerHTML,
        rows: document.getElementById('table-body').innerHTML,
    });
}
(async () => {
    await capture(vm.runInContext(script, browser));
    while (responses.length) await capture(vm.runInContext('loadData()', browser));
    process.stdout.write(JSON.stringify(snapshots));
})();
"""


@pytest.fixture
def signed_in_client(isolated_demo_client, monkeypatch):
    monkeypatch.setattr(auth, "get_current_user", lambda request: {
        "user_id": 1, "username": "test-user", "role": "viewer",
    })
    return isolated_demo_client


@pytest.mark.parametrize(("module", "status", "body", "message"), [
    ("customers", 404, '{"error":"Demo route disabled","code":"isolated_demo_disabled"}',
     "Demo route disabled"),
    ("invoices", 403, '{"detail":"Access denied","error":"Forbidden"}', "Access denied"),
    ("tickets", 500, '{"error":"<img src=x onerror=alert(1)>"}', "<img src=x onerror=alert(1)>"),
    ("campaigns", 401, '{"error":"Authentication required"}', "Authentication required"),
    ("reports", 500, '{"detail":{"info":"internal"},"error":"Report service unavailable"}',
     "Report service unavailable"),
    ("customers", 200, '{"customers":{"name":"Not a list"}}', "Unexpected response format"),
    ("reports", 500, '[{"name":"Error status with a valid array"}]', "HTTP 500"),
    ("reports", 500, 'Gateway unavailable', "HTTP 500"),
])
def test_module_list_recovers_from_api_error(signed_in_client, module, status, body, message):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to execute the rendered module script")

    page = signed_in_client.get(f"/{module}")
    assert page.status_code == 200
    script = next(source for source in re.findall(r"<script[^>]*>(.*?)</script>", page.text, re.S)
                  if f"const MODULE = '{module}';" in source)
    sample = {"id": 1, "name": "Sample", "subject": "Sample", "invoice_number": "Sample"}
    result = subprocess.run(
        [node, "-e", BROWSER_HARNESS],
        input=json.dumps({
            "script": script,
            "responses": [
                (200, json.dumps({module: [sample]})),
                (status, body),
                (200, json.dumps([sample])),
                (200, "[]"),
            ],
        }),
        text=True, capture_output=True, check=True, timeout=5,
    )
    initial, failed, recovered, empty = json.loads(result.stdout)

    assert "Sample" in initial["rows"]
    assert initial["stats"]
    assert message in failed["message"], failed
    assert re.search(r'<[^>]+id="load-error"[^>]+role="alert"', page.text)
    assert not failed["hidden"]
    assert not failed["bannerHtml"]
    assert not failed["stats"]
    assert not failed["rows"]
    assert recovered == initial
    assert empty["hidden"]
    assert f"No {module} found" in empty["rows"]


@pytest.mark.parametrize("enabled", [False, True])
def test_simulation_link_follows_demo_mode(signed_in_client, monkeypatch, enabled):
    from server import main
    from server.middleware import session_gate

    settings = replace(main.cfg, isolated_demo_mode=enabled)
    monkeypatch.setattr(main, "cfg", settings)
    monkeypatch.setattr(session_gate, "cfg", settings)

    page = signed_in_client.get("/customers")
    assert page.status_code == 200
    assert ('href="/settings"' in page.text) is enabled
    settings_page = signed_in_client.get("/settings")
    assert settings_page.status_code == (200 if enabled else 404)
    if not enabled:
        assert settings_page.json()["code"] == "isolated_demo_disabled"
