# HANDOFF: enterprise-crm-portal

Updated: 2026-12-14 from `main` at `5fdac95620043642e6d29ebef2a1d5ac7f3082d7`. Facts below were read from the repo and GitHub on that date; anything not found is marked unknown.

## Purpose
- Enterprise CRM Portal — Deliberately vulnerable CRM/ERP app for OCI security testing and observability demos
- Repo: adibirzu/enterprise-crm-portal (public); default branch `main`.

## Done
- Latest commit on `main`: 2026-12-10 fix(ui): guard CRM stats/table rendering against non-array API error responses (OCD-840) (#36)
- Recent history:
  - 5fdac95 2026-12-10 fix(ui): guard CRM stats/table rendering against non-array API error responses (OCD-840) (#36)
  - 331cd30 2026-12-10 feat(deploy): delegate ARM builds to working-tenant builder with PQC SSH (OCD-840) (#35)
  - 729dafb 2026-12-10 fix(k8s): harden CRM deployment security contexts (OCD-840) (#34)
  - 75c156a 2026-12-03 fix(crm): gate isolated demo mode (#32)
  - 440ceab 2026-11-28 chore: group dependency updates and document demo decision (#28)

## Next
1. Review and land or close the 8 open PR(s) listed below.

## Branch and PR
- Base: `main` at `5fdac95620043642e6d29ebef2a1d5ac7f3082d7`.
- Open PRs:
  - #37 chore(deps): bump the minor-patch group across 1 directory with 23 updates (`dependabot/pip/minor-patch-fea1637356`) https://github.com/adibirzu/enterprise-crm-portal/pull/37
  - #31 chore(deps): update alembic requirement from <2.0,>=1.13 to >=1.20.1,<2.0 (`dependabot/pip/alembic-gte-1.20.1-and-lt-2.0`) https://github.com/adibirzu/enterprise-crm-portal/pull/31
  - #30 chore(deps): bump oracledb from 3.4.2 to 26.2.0 (`dependabot/pip/oracledb-26.2.0`) https://github.com/adibirzu/enterprise-crm-portal/pull/30
  - #22 chore(deps): bump hashicorp/setup-terraform from 3 to 4 (`dependabot/github_actions/hashicorp/setup-terraform-4`) https://github.com/adibirzu/enterprise-crm-portal/pull/22
  - #21 chore(deps): bump actions/setup-python from 5 to 7 (`dependabot/github_actions/actions/setup-python-7`) https://github.com/adibirzu/enterprise-crm-portal/pull/21
  - #20 chore(deps): bump terraform-linters/setup-tflint from 4 to 6 (`dependabot/github_actions/terraform-linters/setup-tflint-6`) https://github.com/adibirzu/enterprise-crm-portal/pull/20
  - #19 chore(deps): bump aquasecurity/trivy-action from 0.24.0 to 0.36.0 (`dependabot/github_actions/aquasecurity/trivy-action-0.36.0`) https://github.com/adibirzu/enterprise-crm-portal/pull/19
  - #18 chore(deps): bump actions/setup-node from 4 to 7 (`dependabot/github_actions/actions/setup-node-7`) https://github.com/adibirzu/enterprise-crm-portal/pull/18
- Open issues (up to 10):
  - none

## Resume
```sh
git clone https://github.com/adibirzu/enterprise-crm-portal.git && cd enterprise-crm-portal
python3 -m pytest
```
- CI workflows: mkdocs-deploy.yml, security-gates.yml.

## Do not repeat
- unknown: no record of failed attempts or already-green checks was found in the repo.

## Model or lane
- Follow fleet policy: the author and the reviewer come from different model families; Adi decides merges and deploys.
- Repo-specific model rules: see `AGENTS.md` and `CLAUDE.md`.

## Pointers
- Status owner: unknown.
- Other state files present: `AGENTS.md`, `CLAUDE.md`.
- Re-check with `python3 -I tools/hl-handoff-audit.py --check --repo .` from harness-library.
