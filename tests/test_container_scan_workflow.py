import shlex
import shutil
import sys
from contextlib import chdir
from pathlib import Path
from unittest import TestCase

import pytest
import yaml

pytest_plugins = ("pytester",)

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/security-gates.yml"
CONTRACT_TEST = "tests/test_k8s_security_contract.py"
BLOCK_FASTAPI = """
import runpy
import sys

class BlockFastAPI:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition('.')[0] == 'fastapi':
            raise ModuleNotFoundError("No module named 'fastapi'", name=fullname)

sys.meta_path.insert(0, BlockFastAPI())
runpy.run_module('pytest', run_name='__main__')
"""


def container_scan_steps():
    return yaml.safe_load(WORKFLOW.read_text())["jobs"]["container-scan"]["steps"]


class TestContainerScanWorkflow(TestCase):
    @pytest.fixture(autouse=True)
    def isolate_subprocesses(self, pytester, monkeypatch):
        self.pytester = pytester
        monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
        monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)

    def test_runs_release_contract_without_fastapi(self):
        step = next(
            step for step in container_scan_steps()
            if step.get("name") == "Verify Kubernetes release contract"
        )
        (command,) = [
            shlex.split(line) for line in step["run"].splitlines()
            if line.startswith("python -m pytest ")
        ]
        args = command[3:]
        self.assertIn(CONTRACT_TEST, args)
        self.assertLessEqual(set(args), {"--noconftest", "-q", CONTRACT_TEST})
        with chdir(ROOT):
            result = self.pytester.run(sys.executable, "-IBc", BLOCK_FASTAPI, *args, timeout=60)
        self.assertEqual(result.ret, pytest.ExitCode.OK, str(result.stderr))
        self.assertIn("--noconftest", args)

    def test_renders_both_workloads_before_scanning(self):
        steps = container_scan_steps()
        render_index = next(
            index for index, step in enumerate(steps)
            if step.get("name") == "Render both workloads with a synthetic digest"
        )
        workspace = self.pytester.path
        shutil.copy(ROOT / "README.md", workspace)
        shutil.copytree(ROOT / "deploy/k8s", workspace / "deploy/k8s")
        result = self.pytester.run("bash", "-eo", "pipefail", "-c", steps[render_index]["run"], timeout=60)
        self.assertEqual(result.ret, 0, str(result.stderr))
        (render_dir,) = workspace.glob("crm-render.*")
        self.assertEqual({path.name for path in render_dir.glob("*.yaml")}, {"standard.yaml", "atp.yaml"})
        for variant in ("standard", "atp"):
            resources = list(yaml.safe_load_all((render_dir / f"{variant}.yaml").read_text()))
            self.assertEqual({resource["kind"] for resource in resources}, {"Deployment", "Service"})
            deployment = next(resource for resource in resources if resource["kind"] == "Deployment")
            (app,) = deployment["spec"]["template"]["spec"]["containers"]
            self.assertEqual(app["image"], f"registry.example.invalid/team/crm@sha256:{'0' * 64}")
            env_names = {entry["name"] for entry in app["env"]}
            self.assertEqual("ATP_CONNECTION_NAME" in env_names, variant == "atp")

        scan = steps[render_index + 1]
        self.assertTrue(scan["uses"].startswith("aquasecurity/trivy-action@"))
        self.assertEqual(scan["with"], {
            "scan-type": "config",
            "scan-ref": ".",
            "severity": "HIGH,CRITICAL",
            "exit-code": "1",
        })
