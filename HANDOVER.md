# Handover

## 2026-12-10: OCD-840 CRM module list error handling

- Module lists validate HTTP status and the list shape before rendering stats or rows. Failed requests clear the previous results and show the API message as text. Refresh recovers when the API returns a valid list.
- The sidebar shows Simulation only when isolated demo mode is enabled. The existing `/settings` and demo API gates still return 404 when disabled. This change adds no runtime variables or cross-service contract changes.
- Local regression tests reproduced the error before the fix and passed afterward against rendered templates with simulated API responses. Live deployment and acceptance were outside this change.

## 2026-12-10: OCD-840 CRM Kubernetes hardening and C1 verification

- Rebased the Kubernetes hardening work on `origin/main` at `75c156a` (PR #32). Main already pins the image and pod to UID and GID 10001, disables service-account token mounting, restricts capabilities, and provides a 256 MiB `/tmp` volume. The manifests explicitly set `TMPDIR=/tmp` so imported environment values cannot redirect Python scratch files. The image sets `PYTHONDONTWRITEBYTECODE=1`.
- The 2026-11-23 C1 report on `adibirzu/c1-crm-verify` recorded 57 passing local tests at an older base, but its local acceptance failed. Its environment did not match all pinned dependencies, its browser telemetry checks used stubs, and its SBOMs omitted declared requirements. Those results do not establish provider verification or release acceptance.
- C1 reported missing order replay handling at that older base. Current code stores the request and token in `source_payload` and implements replay and conflict handling; `tests/test_order_replays.py` covers local SQLite cases. A live database retry and the installed uniqueness constraint remain unverified here.
- Runtime verification of the deployed image, writable scratch volume, identity, and OCI integration remains outstanding. Local manifest tests and scans do not establish deployment or release acceptance.
- Local CI on the rebased tree: full pytest passed with 284 passed and 3 skipped; smoke tests passed with 14 passed. Dependency audit, added-line secret scan, MkDocs, Trivy, Bandit, and security-selected Ruff passed. Semgrep exited 7 with no diagnostic in its receipt log. Terraform formatting targeted the absent `deploy/terraform` directory and `tflint` was unavailable. The Node audit was unavailable because the root package manifest and lockfile are absent. The overall local CI gate failed.

## 2026-12-15 — OCD-840 CRM sidebar and Files

- Files lists and searches metadata from the existing process-local upload directory. Signed-in users can upload supported documents up to 10 MiB. Duplicate names return HTTP 409. An empty directory stays empty and the page offers the upload action.
- The four legacy Files telemetry paths still require isolated demo mode. Other demo navigation follows the same gate as its API. Admin navigation follows the administrator role, and Dashboard summary still requires a session.
- The sidebar regression suite exercises all 16 destinations with local synthetic data. It covers file listing and multipart upload, campaign date input, lead listing across campaigns, and Simulation selector population. The UI keeps its CSP nonces and telemetry hooks.
- No environment, deployment, or cross-service contract changes. Uploads use temporary storage local to a single process. This work has local verification only.
- Final local checks passed. The full `pytest -q` run passed 327 tests when its macOS gate tests could apply their own sandbox policies. Headless Chrome exercised all 16 destinations at 1440 × 900 and 390 × 844, including record details and file upload read-back. The redacted directory secret scan reported zero leaks after a generated Python bytecode cache was moved outside the worktree.

## 2026-12-16 OCD-840 follow-up

- The live service reported the source revision from merged PR #39. The public probes returned a sign-in redirect for `/files`, session-required for `/api/files`, and a connected database from `/ready`.
- New uploads store metadata and bytes in `crm_documents` through the configured CRM database. Every replica can list those uploads. File bodies stay out of list queries, and the database enforces unique filenames. Existing temporary uploads are not migrated. Isolated demo listings can still show the local fixtures on the replica that owns them.
- Standalone Compose initializes integer activity flags. Startup converts the older PostgreSQL Boolean flags while preserving the stored values and skips bulk seeding when the database already contains customer or catalog records. The SQL seed creates campaigns without referring to users the application has yet to create.
- Simulation uses the database dialect for random selection and the schema defaults for creation timestamps. Oracle startup no longer logs its configured connection identifier. No new environment variables are required.
- A disposable PostgreSQL 15 instance passed authenticated checks for the 16 destinations against both a fresh Compose schema and an older partially initialized schema. Both checks exercised file upload and byte read-back, as well as five Simulation record-creation actions. Headless Chrome checked the 16 destinations and Files interactions at desktop and mobile widths. Consolidated Autonomous Database, live Vault injection, and OCI APM/RUM ingestion still require provider verification.

## 2026-12-25 OCD-840 C27 CI repair and continuation

- **Code-backed.** PR #39 added Files listing and upload. PR #40 moved new
  uploads into `crm_documents`. Every replica must share the same CRM database
  and schema. Confirm the unique filename constraint, metadata-only listing,
  and 10 MiB upload cap. Legacy replica-local files require an explicit
  migration decision. See the [Files and secrets deployment
  contract](README.md#files-and-secrets-deployment-contract).
- **Configured.** The OKE manifests consume `crm-portal-secrets`. The OCI-DEMO
  Vault and External Secrets Operator path needs a scoped `ExternalSecret`
  that populates that Secret in the workload namespace. Verify readiness and
  expected key names. Keep values in Vault and the private runtime binding.
- **Provider verified (historical GitHub run).** Run `49882714685` at base
  `2611b357d7930a781400261df74ae6a92f9324fd` failed unit tests, Semgrep, and
  Terraform lint. The container job failed during Trivy action resolution.
- **Locally verified.** The full Python suite passed 341 tests. Bandit, Ruff
  security rules, and the same three Semgrep rule packs passed. Terraform lint
  records a skip for this Terraform-free tree. A disposable nested module
  exercised Terraform formatting and validation and TFLint, including failing
  fixture cases. The Terraform for shared infrastructure is owned upstream.
- **Code-backed.** Isolated demo reporting executes three registered read-only
  count queries for customers, orders, and reports. The import endpoint accepts
  base64-encoded JSON objects. Invoice templates and export previews use
  literal text. Demo key generation is random. Bound queries and rejection
  events retain telemetry without the prior execution paths. Update exercises
  that expected the old SQL, deserialization, template, or key behavior.
- **Unverified.** Hosted checks on the fix, live shared Files read-back on
  consolidated Autonomous Database, live ESO materialization, OCI APM/RUM,
  and release acceptance.

### PR dispositions

The W1-B proposals are recorded against a fresh GitHub snapshot. All eight
open dependency PRs currently report failed unit, SAST, Terraform, and
container jobs.

| PRs | Disposition |
| --- | --- |
| #37 | Hold the grouped Python upgrades. Review the resolved versions and overlap with #30 and #31, then run the full suite and the audit. |
| #31, #30 | Hold for Alembic migration and Oracle driver tests against an authorized disposable database. |
| #22, #21, #20, #18 | W1-B candidates for a workflow-only batch. Rebase, verify pinned action revisions and runner compatibility, and rerun hosted checks before any approved merge. |
| #19 | Reconcile with this branch's pinned Trivy v0.36.0 action. Close as superseded only after the replacement lands and an owner approves. |
| #28, #32, #34–#36 | Merged. |
| #23–#27, #29, #33 | Closed unmerged. |

### NASA 60-second cold start

1. Run `git status --short --branch` and `git log --oneline origin/main..HEAD`.
   The local repair branch is `fix/OCD-840-crm-ci-sast-tflint-and-handover`.
2. Run `gh-axi run view 49882714685 --log-failed` for the base failure and
   `gh-axi pr list --state open` for fresh triage. Read
   [Local CI gate](docs/local-ci-gate.md) for tool and rule-pack setup.
3. With the documented tools and dependencies, run `python3.12 -m pytest -q`,
   `ruff check --select S server`, and
   `gitleaks git --redact --log-opts='origin/main..HEAD' .`.
4. Before proposing a PR, obtain cross-family review and authorization to
   publish. Before an approved deployment, verify the Vault binding and run
   the authenticated multi-replica Files and OCI telemetry checks.
