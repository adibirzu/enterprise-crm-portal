from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def load_yaml(path):
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


def test_dependabot_groups_and_limits_cover_all_ecosystems():
    updates = load_yaml(ROOT / '.github/dependabot.yml')['updates']
    assert updates
    for update in updates:
        assert 0 <= int(update['open-pull-requests-limit']) <= 5
        assert any(
            {'minor', 'patch'} <= set(group.get('update-types', []))
            and '*' in group.get('patterns', ['*'])
            for group in update['groups'].values()
        )


def test_security_gates_run_for_all_dependency_pull_requests():
    workflow = load_yaml(ROOT / '.github/workflows/security-gates.yml')
    event = workflow['on']['pull_request']
    assert not event or not any(key in event for key in ('paths', 'paths-ignore', 'branches', 'branches-ignore', 'types'))
    jobs = workflow['jobs']
    commands = '\n'.join(step.get('run', '') for job in jobs.values() for step in job['steps'])
    for command in ('pytest', 'ruff', 'bandit', 'pip-audit'):
        assert command in commands
    assert any('gitleaks/gitleaks-action@' in step.get('uses', '') for job in jobs.values() for step in job['steps'])


def test_security_gates_provision_test_renderers_and_enforce_semgrep_findings():
    jobs = load_yaml(ROOT / '.github/workflows/security-gates.yml')['jobs']
    unit_steps = jobs['unit-tests']['steps']
    assert any('pytest-asyncio' in step.get('run', '') for step in unit_steps)
    for name in ('unit-tests', 'container-scan'):
        assert any(
            step.get('uses', '').startswith('azure/setup-kubectl@')
            for step in jobs[name]['steps']
        )

    semgrep = next(
        step['run'].split()
        for step in jobs['python-sast']['steps']
        if step.get('name') == 'Semgrep OWASP'
    )
    assert semgrep[:2] == ['semgrep', 'scan']
    assert {'--error', 'p/owasp-top-ten', 'p/python', 'p/fastapi'} <= set(semgrep)
