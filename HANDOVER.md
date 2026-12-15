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
