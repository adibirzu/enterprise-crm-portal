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
