# Enterprise CRM Portal

Cloud-native CRM application built for **OCI Observability** demonstration. Showcases APM, Stack Monitoring, Logging, Log Analytics, Operations Insights, and DB Management integration as modular add-ons.

**Deployment profile:** CRM operations portal on OKE with shared-DB shop integration

## Architecture

```
                                +------------------+
    Users ──────────────────────│  OCI Load        │
                                │  Balancer        │
                                +--------+---------+
                                         |
                                +--------v---------+
                                |  FastAPI App      |
                                |  (Port 8080)      |
                                |                   |
                                |  - 12 CRM modules |
                                |  - 73 API routes  |
                                |  - 8+ spans/req   |
                                |  - RUM injection  |
                                +--------+---------+
                                         |
                                +--------v---------+
                                |  Oracle ATP       |
                                |  (shared w/ Shop) |
                                +-------------------+

    OCI Observability (modular add-ons):
    ├── OCI APM ──────────── Traces, Topology, Trace Explorer
    ├── OCI APM RUM ──────── Real User Monitoring
    ├── OCI Logging ──────── Structured logs → Log Analytics
    ├── OCI Monitoring ───── Custom metrics + Alarms
    ├── Stack Monitoring ─── Application topology + health
    ├── DB Management ────── Performance Hub, SQL Monitor
    ├── Ops Insights ─────── SQL Warehouse, capacity planning
    └── Prometheus ────────── /metrics endpoint (always on)
```

## Deployment Bill of Materials

Full minimum-required resource/cred/tool list for a new-tenancy deploy:
[octo-drone-shop/deploy/BOM.md](https://github.com/adibirzu/octo-drone-shop/blob/main/deploy/BOM.md)
— the shop side owns the authoritative BOM because the shop's deploy
scripts (`pre-flight-check.sh`, `init-tenancy.sh`) validate against it
and the Resource Manager schema is generated from the same source of
truth.

## Deployment paths

Three supported install paths, same container image on each:

| Path | Entry point | When to use |
|---|---|---|
| OKE (Kubernetes) | [Kubernetes deployment](#kubernetes-deployment) | Production / HA |
| OCI Resource Manager stack | [octo-drone-shop/deploy/resource-manager/](https://github.com/adibirzu/octo-drone-shop/tree/main/deploy/resource-manager) | One-click observability + WAF bootstrap (shared with the shop) |
| Unified single VM | [octo-drone-shop/deploy/vm/](https://github.com/adibirzu/octo-drone-shop/tree/main/deploy/vm) | Runs shop + CRM on one VM against ATP (demos, workshops, air-gapped) |

See [deployment-options](https://adibirzu.github.io/octo-drone-shop/getting-started/deployment-options/) for the full matrix.

## Cross-service integration contract

This service pairs with the [OCTO Drone Shop](https://github.com/adibirzu/octo-drone-shop). The integration is symmetric on both sides:

| Concern | Value |
|---|---|
| Canonical shop URL env var | `SERVICE_SHOP_URL` (legacy aliases: `OCTO_DRONE_SHOP_URL`, `MUSHOP_CLOUDNATIVE_URL`) |
| Canonical shared-key env var | `INTERNAL_SERVICE_KEY` (legacy alias: `DRONE_SHOP_INTERNAL_KEY`) |
| Required header on cross-service POST | `X-Internal-Service-Key: $INTERNAL_SERVICE_KEY` |
| Order dedup fields (accepted + stored verbatim) | `source_system`, `source_order_id`, `idempotency_token` |
| Machine-readable contract | `GET /api/integrations/schema` (OpenAPI 3.1 subset) |

`POST /api/orders` refuses unauthenticated callers whenever
`INTERNAL_SERVICE_KEY` is configured; when the key is empty the endpoint
continues to accept anonymous traffic for back-compat with existing
deployments. See [docs-site/integrations/cross-service-contract.md](docs-site/integrations/cross-service-contract.md) for the full protocol.

## OCI Observability Add-Ons

Each observability service is **independently activatable** — deploy the app first, enable observability later. No code changes required.

| Add-On | Env Vars to Set | What You Get |
|--------|----------------|--------------|
| **APM (Traces)** | `OCI_APM_ENDPOINT`, `OCI_APM_PRIVATE_DATAKEY` | 8+ spans/request, distributed traces, topology |
| **APM (RUM)** | `OCI_APM_RUM_ENDPOINT`, `OCI_APM_RUM_PUBLIC_DATAKEY` | Browser performance, session explorer |
| **Logging** | `OCI_LOG_ID`, `OCI_LOG_GROUP_ID` | Structured JSON logs with trace correlation |
| **Log Analytics** | Enable via OCI Console on log group | Search by `oracleApmTraceId`, saved searches |
| **Stack Monitoring** | Enable via OCI Console | Application topology, health dashboard |
| **DB Management** | `ensure_db_observability.sh` | Performance Hub, SQL Monitor, AWR |
| **Ops Insights** | `ensure_db_observability.sh` | SQL Warehouse, capacity planning |
| **Monitoring** | `OCI_COMPARTMENT_ID` | Custom metrics, alarms, health checks |
| **Prometheus** | Always enabled | `/metrics` endpoint for Grafana |
| **Splunk HEC** | `SPLUNK_HEC_URL`, `SPLUNK_HEC_TOKEN` | External SIEM forwarding |

### Metrics Export Note

OCI APM is used for traces and RUM. The application metrics module no longer
adds an OTLP metric exporter on the private APM metrics path, because that path
returned `404` for metric ingestion. Application metrics are served through
Prometheus `/metrics`; platform alarms can use OCI Monitoring custom metrics
where configured. When OCI APM is configured, the standalone OpenTelemetry
initialization still exports process runtime metrics (APM App Servers) over
OTLP.

### Minimal Deploy (No Observability)

```bash
# Works with just database — all observability is optional
cp deploy/credentials.template deploy/credentials.env
export ORACLE_DSN="myatp_low"
export ORACLE_PASSWORD="<password>"
export BOOTSTRAP_ADMIN_PASSWORD="<bootstrap-admin-password>"
docker compose up -d
```

### Full Observability Deploy

```bash
# Add observability progressively
export OCI_APM_ENDPOINT="https://<apm-endpoint>"
export OCI_APM_PRIVATE_DATAKEY="<key>"
export OCI_LOG_ID="ocid1.log...."
export OCI_COMPARTMENT_ID="ocid1.compartment...."
# Restart — observability activates automatically
```

## CRM Modules (12)

| Module | Prefix | Routes | Functionality |
|--------|--------|--------|---------------|
| `auth` | `/api/auth` | 7 | Login, register, session, SSO (IDCS OIDC + PKCE) |
| `customers` | `/api/customers` | 4 | Customer CRUD with search and filter |
| `orders` | `/api/orders` | 6 | Order management, backlog tracking, external sync |
| `products` | `/api/products` | 3 | Product catalog management |
| `invoices` | `/api/invoices` | 4 | Invoicing, PDF generation, payment |
| `tickets` | `/api/tickets` | 4 | Support ticket management |
| `reports` | `/api/reports` | 3 | Custom report builder |
| `files` | `/api/files` | 5 | File upload/download management |
| `admin` | `/api/admin` | 6 | User management, audit logs, config |
| `campaigns` | `/api/campaigns` | 6 | Campaign + lead management |
| `shipping` | `/api/shipping` | 6 | Shipment tracking, warehouse management |
| `analytics` | `/api/analytics` | 6 | Overview, geo, funnel, revenue |
| `simulation` | `/api/simulate` | 15+ | Chaos engineering, data generation |
| `integrations` | `/api/integrations` | 6 | Cross-service topology, health probes |
| `observability` | `/api/observability` | 6 | 360 dashboard, console URLs |

## Trace Depth (8+ Spans per Request)

```
middleware.entry ─── IP, user-agent, URL
  ├── auth.check ─── session/token validation
  ├── request.validate ─── content type, WAF headers
  ├── {module}.{action} ─── route handler (auto-instrumented)
  │   └── db.query.* ─── SQLAlchemy (auto) + SQL_ID
  ├── ATTACK:{TYPE} ─── security span (if detected)
  └── response.finalize ─── status code, duration, correlation_id
```

## Cross-Service Integration

Integrates with [OCTO Drone Shop](https://github.com/adibirzu/octo-drone-shop) via:
- **Order sync** — one-way sync (Shop → CRM) with audit trail
- **Distributed traces** — W3C `traceparent` propagation
- **Shared ATP** — same Oracle ATP instance, session-tagged for OPSI
- **Simulation proxy** — cross-service chaos engineering

## Quick Start

```bash
git clone https://github.com/adibirzu/enterprise-crm-portal.git
cd enterprise-crm-portal
cp .env.example .env
cp deploy/credentials.template deploy/credentials.env
set -a
source deploy/credentials.env
set +a
docker compose up -d
open http://localhost:8080
```

Keep non-secret settings in `.env` and keep secrets in `deploy/credentials.env`
or mounted `*_FILE` secret paths. The runtime now supports both direct env vars
and `*_FILE` variants for `APP_SECRET_KEY`, DB credentials, APM keys, Splunk
tokens, SSO client secrets, the bootstrap admin password, and the cross-service
integration key.

Deployments stay tenancy-portable by using generic endpoint variables such as
`OCTO_DRONE_SHOP_URL`, `CONTROL_PLANE_URL`, and `PLATFORM_BACKEND_URL` rather
than embedding live environment hostnames in tracked files.

## Load Testing (k6)

```bash
k6 run --env BASE_URL=http://localhost:8080 --env LOGIN_PASS='<password>' k6/load_test.js
```

3 scenarios: user browsing (ramp 1→25 VUs), API throughput (20 req/s), security probes.

## Chaos Engineering

The Simulation Lab requires an authenticated session and isolated demo mode.

## Isolated Demo Mode

`ISOLATED_DEMO_MODE` defaults to `false` in every environment. Disabled demo
requests return HTTP `404` with code `isolated_demo_disabled`. Both `/health`
and `/api/health` remain public liveness probes. Enabled demo routes still
require their existing session and role checks.

Set `ISOLATED_DEMO_MODE=true` only in an isolated lab with synthetic data,
dedicated storage and credentials, and network controls that prevent access
to shared or production systems. Compose reads the setting from `.env` or
the shell. For Kubernetes, override the container environment value in a
lab-specific overlay. The standalone script reads the exported setting and
writes it to the application ConfigMap. Recreate the workload after changing
the flag so application processes reload it. Set it back to `false` to disable
the demo routes.

## Kubernetes Deployment

Choose `standard` or `atp`. Both variants deploy the same resources under the
same names. Obtain the approved fully qualified image reference from the release
record as `registry/repository@sha256:<64 lowercase hex digits>`. Record the
digest of the image built from this Dockerfile. The source manifests have an
empty image field and require rendering before use.

From the repository root, load this function in Bash. It checks the image
reference before emitting any Kubernetes resources. It uses local Kustomize
rendering through `kubectl` and removes its temporary inputs on exit.

```bash crm-release-render
render_crm() (
  set -eu
  local manifest image="${2:-}" workdir
  local image_pattern='^[a-z0-9]+(-[a-z0-9]+)*([.][a-z0-9]+(-[a-z0-9]+)*)+(:[0-9]+)?(/[a-z0-9]+(([._]|__|-+)[a-z0-9]+)*)+@sha256:[a-f0-9]{64}$'
  if [[ ! $image =~ $image_pattern ]]; then
    printf '%s\n' 'Supply the approved image digest as registry/repository@sha256:<64 lowercase hex digits>.' >&2
    exit 2
  fi
  case "${1:-}" in
    standard) manifest=deployment.yaml ;;
    atp) manifest=deployment-atp.yaml ;;
    *) printf '%s\n' 'Choose standard or atp.' >&2; exit 2 ;;
  esac

  workdir=$(mktemp -d)
  trap 'rm -rf -- "$workdir"' EXIT
  cp deploy/k8s/"$manifest" "$workdir/release-workload.yaml"
  cp deploy/k8s/kustomization.yaml "$workdir/"
  printf '%s\n' \
    'apiVersion: apps/v1' \
    'kind: Deployment' \
    'metadata:' \
    '  name: enterprise-crm-portal' \
    'spec:' \
    '  template:' \
    '    spec:' \
    '      containers:' \
    '        - name: app' \
    "          image: $image" > "$workdir/release-image.yaml"
  kubectl kustomize "$workdir"
)
```

With `approved_image` set locally, render the chosen variant into a private
file.

```bash
release_manifest=$(mktemp) && render_crm atp "$approved_image" > "$release_manifest"
```

After a successful render, review the output and verify the target context,
the existing secret, and any ATP configuration. Apply the reviewed file.

```bash
kubectl apply -f "$release_manifest"
```

Both workloads run as UID and GID 10001, with a read-only root filesystem and a
256 MiB pod-local `/tmp` for temporary files. See the [Files and secrets deployment
contract](#files-and-secrets-deployment-contract) for shared storage and secret
provisioning.
The release check exercises both variants with a synthetic digest and scans
the rendered YAML for HIGH and CRITICAL configuration findings.

### Files and secrets deployment contract

PR #39 introduced the signed-in Files API and browser page. PR #40 moved new
uploads into `crm_documents` in the configured CRM database. Point all
replicas at the same database and schema. Confirm the table and unique
filename constraint exist and the application can list and insert documents.
The API rejects duplicates with HTTP 409 and caps uploads at 10 MiB. Listing
returns metadata without loading document bodies.

Uploads from the older replica-local directory have no automatic migration.
Isolated demo fixtures can appear only on the replica that owns them. Before
an approved rollout, check the schema and upload a synthetic document through
one replica. Verify the list entry and duplicate rejection through a second
replica. Verify stored bytes through an authorized database check. Include the
document table in the deployment's backup and restore checks.

Both OKE variants require the Kubernetes Secret `crm-portal-secrets` in the
workload namespace. In an OCI-DEMO deployment using OCI Vault and External
Secrets Operator (ESO), the platform owner configures the approved Vault and
scoped secret store. A namespace-scoped `ExternalSecret` maps Vault entries
onto the existing Secret name and keys. Bind the store to the approved OCI
identity and namespace before rollout. Verify the `ExternalSecret` is Ready
and check the target Secret's key names without reading its values. Configure
rotation and the workload restart needed to reload environment variables.
These workload manifests consume the Secret. ESO, its authentication, the
store, and the Vault mappings are platform prerequisites.

Keep values out of Git, image builds, rendered manifest artifacts, and logs.
Follow the [standalone ATP wallet procedure](#standalone-oke-deployment-with-an-atp-wallet)
for the separate read-only wallet mount. Local render and smoke checks leave
live Vault materialization and consolidated Autonomous Database verification
open.

### Standalone OKE deployment with an ATP wallet

Configure `kubectl` for your target cluster and set the required DNS and ATP
wallet inputs listed in [the standalone script](deploy/standalone/deploy.sh).
The script uses a ClusterIP Service and mounts the wallet read-only.

To deploy a prebuilt image, set `approved_image` to its fully qualified
`registry/repository@sha256:<64 lowercase hex digits>` reference, then run:

```bash
SKIP_BUILD=true IMAGE_REF="$approved_image" bash deploy/standalone/deploy.sh
```

To build and push an image, use Docker with Buildx, sign in to OCIR, and set
`OCIR_REGION` and `OCIR_TENANCY`. Run the same script without `SKIP_BUILD`
or `IMAGE_REF`. The script pushes a timestamp tag by default, or the tag you
set in `IMAGE_TAG`. It rejects `latest` and deploys the digest returned by
Buildx. Set `IMAGE_PLATFORM` to the target Linux platform when running from a
non-amd64 host, and use a builder that supports that platform.

## Documentation

| Document | Coverage |
|----------|----------|
| [Platform Docs](https://adibirzu.github.io/octo-drone-shop/) | Full platform documentation (both repos) |
| [OCI Observability Add-Ons](https://adibirzu.github.io/octo-drone-shop/observability/) | How to enable each OCI service |
| [Database Integration](https://adibirzu.github.io/octo-drone-shop/architecture/database-integration/) | Shared ATP architecture |
| [Isolated Demo Mode](#isolated-demo-mode) | Lab-only demo and simulation controls |

## Project Structure

```
enterprise-crm-portal/
├── server/
│   ├── main.py              # FastAPI app (73 routes, 12 modules)
│   ├── config.py            # Environment configuration
│   ├── database.py          # SQLAlchemy ORM + async engine
│   ├── order_sync.py        # External order sync (Drone Shop)
│   ├── modules/             # 12+ CRM modules
│   ├── middleware/           # 5 middleware layers
│   ├── observability/       # OTel + OCI APM + Logging SDK
│   ├── templates/           # Jinja2 HTML (RUM injection)
│   └── static/              # CSS + JS + product images
├── deploy/
│   ├── k8s/                 # Kubernetes manifests
│   └── observability/       # OTel Collector, SLO rules
├── k6/                      # Load testing (3 suites)
├── docs/                    # Additional documentation
├── Dockerfile               # Multi-stage build
├── docker-compose.yml       # App + PostgreSQL
└── requirements.txt
```

---

## Observability + Security v2 (wave 1 + 2)

Additive enhancement layer shared with the Octo Drone Shop and the OCI
Coordinator. The CRM is the **sole controller** of chaos scenarios — the
Shop has zero write endpoints.

### What changed

* **Workflow-aware logs + traces** — same contract as the shop:
  `trace_id`, `span_id`, `request_id`, `workflow_id`, `workflow_step`.
* **Chaos admin surface** — `/admin/chaos` (role: `chaos-operator`).
  Presets, TTL-bounded apply, clear, and an audit log consumed by the
  `octo-chaos-audit` Log Analytics parser.
* **Security headers** — HSTS, CSP nonce, `X-Frame-Options` allowing
  the ops portal (via `OPS_DOMAIN`) to embed the admin page.
* **WAF + LA pipelines** — same Terraform module as the shop, via
  `deploy/env.template` and the root-stack variables.
* **CI gates** — `.github/workflows/security-gates.yml`.

### Replicate in your tenancy

Same steps as the Shop README — the two apps share the same deployment
shape and secret-handling model. Set `CHAOS_ADMIN_ROLE` if you want a
different IDCS role name than the default (`chaos-operator`).

### Safe defaults

- `CHAOS_ENABLED=false`
- `WAF_MODE=DETECTION`
- `AUTOREMEDIATE_ENABLED=false`

Further detail: `docs/observability-v2/` (mkdocs nav).
