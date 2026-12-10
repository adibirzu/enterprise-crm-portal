"""Kubernetes manifests keep the app usable with an immutable root filesystem."""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
MANIFESTS = ("deployment.yaml", "deployment-atp.yaml")


@pytest.fixture(params=MANIFESTS)
def pod(request):
    documents = list(yaml.safe_load_all((ROOT / "deploy/k8s" / request.param).read_text()))
    assert [document["kind"] for document in documents] == ["Deployment", "Service"]
    spec = documents[0]["spec"]["template"]["spec"]
    assert len(spec["containers"]) == 1
    return spec


@pytest.mark.parametrize("field,expected", [
    ("readOnlyRootFilesystem", True),
    ("allowPrivilegeEscalation", False),
    ("capabilities", {"drop": ["ALL"]}),
])
def test_container_security_context(pod, field, expected):
    assert pod["containers"][0].get("securityContext", {}).get(field) == expected


@pytest.mark.parametrize("field,expected", [
    ("runAsNonRoot", True),
    ("runAsUser", 10001),
    ("runAsGroup", 10001),
    ("fsGroup", 10001),
    ("seccompProfile", {"type": "RuntimeDefault"}),
])
def test_pod_security_context(pod, field, expected):
    assert pod.get("securityContext", {}).get(field) == expected


def test_upload_and_python_scratch_space(pod):
    container = pod["containers"][0]
    mount = next(m for m in container.get("volumeMounts", []) if m["mountPath"] == "/tmp")
    assert mount.get("readOnly", False) is False
    volume = next(v for v in pod["volumes"] if v["name"] == mount["name"])
    assert volume["emptyDir"] == {"sizeLimit": "256Mi"}
    env = {item["name"]: item.get("value") for item in container["env"]}
    assert env["TMPDIR"] == "/tmp"
    assert "ENV PYTHONDONTWRITEBYTECODE=1" in (ROOT / "Dockerfile").read_text()


def test_serving_contract_is_preserved(pod):
    container = pod["containers"][0]
    assert container["ports"] == [{"containerPort": 8080}]
    for probe, path in [
        ("startupProbe", "/health"), ("livenessProbe", "/health"), ("readinessProbe", "/ready"),
    ]:
        assert container[probe]["httpGet"] == {"path": path, "port": 8080}
    assert container["startupProbe"]["failureThreshold"] == 12
    assert container["resources"] == {
        "requests": {"cpu": "100m", "memory": "256Mi"},
        "limits": {"cpu": "500m", "memory": "512Mi"},
    }
    assert container["envFrom"][0]["secretRef"]["optional"] is False
    env = {item["name"]: item.get("value") for item in container["env"]}
    assert env["APP_RUNTIME"] == "oke"
    assert env["ORDERS_SYNC_ENABLED"] == "true"
    assert env["ORDERS_SYNC_INTERVAL_SECONDS"] == "300"
