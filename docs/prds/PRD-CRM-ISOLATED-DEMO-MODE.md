# Isolated CRM demo mode decision

Status: Proposed. Owner decision required. No runtime change is authorized by this document.

The proposal below concerns anonymous access to synthetic workflows. The
implemented `ISOLATED_DEMO_MODE` setting gates existing lab routes and retains
their authentication requirements. See [deployment guidance](../../README.md#isolated-demo-mode).

## Problem and Tuesday constraint

An unattended demonstration needs predictable access to synthetic CRM data. The current session gate means CRM pages and most APIs require a session, so an assumption that all demo routes are open is incorrect at this revision. Changing access before Tuesday could interrupt the walkthrough or expose data. Preserve the current behavior through the demo unless the owner explicitly authorizes a change.

An isolated mode could reduce setup friction, but a flag alone cannot isolate data, credentials, or network access. The owner must decide whether that convenience warrants a separate, bounded deployment after the demo.

## Current state

The following inventory is code-backed at the base revision, not proof of a deployed configuration.

- `server/middleware/session_gate.py` allows `/static/` and `/api/auth/` prefixes. It also allows GET `/login`, `/favicon.ico`, `/health`, `/api/health`, `/ready`, `/metrics`, `/metrics/`, and `/api/integrations/schema`, plus POST `/api/analytics/track`.
- Other paths require a session. Anonymous API requests receive 401; browser requests redirect to `/login`. Saturation, timeout, or an unavailable session store returns 503 with retry guidance. `server/modules/auth.py` resolves the `session_id` cookie or `x-session-id` header against the session store. The gate does not treat an arbitrary authorization header as a session.
- POST `/api/orders` with an `x-internal-service-key` header bypasses the session lookup, but `server/modules/orders.py` requires exactly one configured matching key before processing. A header's presence alone is not authorization.
- CRM pages such as `/customers`, `/orders`, and `/admin` and their non-exempt APIs are session-gated. `server/chaos/admin.py` also applies a role dependency to chaos administration. The dependency reads roles from `request.state.session`; its interaction with the gate's `request.state.current_user` needs verification before relying on operator access.
- `server/modules/auth.py` validates OIDC ID token signatures, issuer, audience, expiry, and nonce in the SSO flow. Its `_decode_jwt_claims` helper decodes without signature verification and must not be used for authorization. `server/main.py` permits an Authorization header in configured CORS, which does not itself authenticate a request.
- `server/main.py` exposes `/health` and `/api/health` for liveness and `/ready` for database readiness. Public access to these routes does not establish readiness of the full user journey.

## Proposed environment contract and architecture

`ISOLATED_DEMO_MODE` is a proposed configuration name, not a current setting. If approved, accept an explicit boolean and reject invalid values at startup. Default to false both before and after sign-off. Enabling it must require a separately provisioned synthetic dataset, dedicated storage and credentials, and deployment controls that prevent access to real tenant data. Do not trust a client-supplied tenant identifier. Keep operator and service authentication independently enforced. The exact route allowlist and identity model require owner approval.

| Setting and conditions | Proposed behavior |
| --- | --- |
| Unset or false | Preserve the existing session gate and its public exceptions. |
| True with validated isolation and approved route allowlist | Allow only approved synthetic demo journeys. Keep operator and service operations gated. |
| True with missing or invalid isolation configuration | Fail startup closed. Do not fall back to an open deployment or a real data store. |
| Invalid flag value | Fail startup closed. |

Synthetic fixtures must contain no real personal or customer data. Storage, caches, background jobs, outbound integrations, telemetry, and backups must remain scoped to the synthetic deployment. Resetting fixtures must not affect another deployment. No production rollout follows from local tests.

## Owner decision options

1. Keep the current session-gated experience and improve unattended sign-in procedures.
2. Approve a post-demo isolated deployment with a narrow route allowlist and the controls above.
3. Defer the feature pending a threat model, isolation proof, and ownership of fixture lifecycle.

The owner must select an option, define the demo routes and operator roles, approve the data and network boundary, and authorize implementation and deployment separately. No selection is recorded here.

## Acceptance criteria

- The default preserves existing route and session behavior, including failure responses and order service-key validation.
- Enabled mode exposes only owner-approved journeys against an independently isolated synthetic dataset. Operator and integration operations retain their required authorization.
- Invalid or incomplete configuration prevents startup. Client headers and unverified JWT claims cannot choose tenant scope or grant access.
- Fixture reset, telemetry, outbound calls, caches, and backups cannot cross the isolation boundary. Tests demonstrate the boundary and absence of real data.
- The owner approves a route matrix, threat model, deployment plan, rollback, and explicit post-demo activation before runtime implementation or rollout.

## Verification and rollout

First capture existing anonymous, session, service-key, and operator behavior in tests. Then test both flag states, invalid settings, missing isolation dependencies, tenant-boundary attempts, and each approved route and method. Verify JWT and header rejection, fixture reset boundaries, and outage behavior. Run the full project checks and inspect the generated deployment configuration. Local tests establish code behavior only.

After owner approval, implement behind the default-off flag. Deploy to a separately authorized isolated environment and independently verify data isolation and the complete walkthrough. Record the deployment and acceptance evidence before considering a wider rollout. Roll back by disabling the flag and redeploying the last approved configuration; retain the synthetic environment for investigation until its owner approves cleanup.
