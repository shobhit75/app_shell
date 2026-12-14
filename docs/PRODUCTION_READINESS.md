# AgentSphere production-readiness gate

## Current state

The Vercel Preview deployment is a validation environment only and uses the
deterministic mock LLM provider. It does not automatically ingest the full
synthetic dataset during serverless cold start; set `APP_SEED_SYNTHETIC_DATA=true`
only for a deliberate one-time preview seed operation. The runtime now
supports PostgreSQL through `APP_DATABASE_URL`; SQLite remains the local/test
default. PostgreSQL schema changes are applied separately with a privileged
migration URL; the running application must use a non-owner, non-BYPASSRLS
role. A successful `/healthz` response proves only that FastAPI starts;
`/readyz` verifies that the configured database schema is reachable.

The Vercel Production entrypoint now deliberately returns HTTP 503 with a
sanitized blocker list. This is intentional fail-closed behaviour. Supplying
environment variables alone cannot turn the current SQLite/HMAC implementation
into a production service.

## Required engineering work

### 1. Durable PostgreSQL runtime store

- The PostgreSQL adapter now implements the shared Store API with psycopg 3,
  a bounded connection pool, transaction-local tenant context and qmark SQL
  adaptation. SQLite remains the local/test default.
- Versioned migrations cover shared runtime tables and EnterpriseX P2P tables.
  The application runtime role must be a non-owner, non-BYPASSRLS role; RLS
  applies both row visibility and write checks.
- Chunk embeddings use pgvector(256). Similarity ranking is still performed
  in Python after tenant and role filtering; the HNSW index is present but not
  yet used by the retrieval query.
- Migrations are applied separately with `APP_DATABASE_MIGRATION_URL` using
  `python scripts/migrate.py`. Never add this privileged URL to the Vercel
  runtime. Set `APP_DATABASE_URL` to the least-privilege application role.
- Verified the current Vercel Preview: `/healthz` returned HTTP 200 and
  `/readyz` returned HTTP 200 with `db=true`.
- Verified live Neon tenant isolation as `agentsphere_app`: `bypass_rls=false`,
  a row written under tenant A was invisible under tenant B, and the test row
  was cleaned up. The CI PostgreSQL integration suite also passed transaction
  rollback/pool reuse and idempotent entity-seed tests.
- The CI live-smoke job is not wired to Neon credentials and was skipped;
  the health and tenant-isolation checks above were executed directly against
  the dedicated Preview deployment and Neon branch.
- Still complete end-to-end API tests for document ingestion/role filtering,
  approval atomicity, and checkpoint resume/rollback against the Preview DB.
- Rehearse managed database backup/restore, migration rollback, connection
  pooling, and connection-limit runbooks.

### Preview synthetic data seeding

- The committed AgentSphere fixture contains 55 deterministic, synthetic records
  across tenants `acme` and `globex`; it includes access-role restrictions,
  cross-tenant, deleted, revoked, injection and PII canaries.
- Preview-only seeding is an explicit command, not an API endpoint:
  `python scripts/seed_preview.py --dry-run` validates the dataset checksum,
  and `python scripts/seed_preview.py --confirm-preview-seed` performs the
  idempotent write. Set `APP_ENV=preview`, `APP_DOMAIN=agentsphere`, and
  `APP_DATABASE_URL` to the dedicated Neon `agentsphere_app` URL first.
- The script refuses non-Neon hosts, a database other than `agentsphere`,
  roles other than `agentsphere_app`, missing migrations, superuser access,
  or roles that bypass RLS. It never deletes existing records.
- Repeated runs preserve current state: unchanged documents are not rewritten,
  domain seed rows are inserted only when missing, and deleted/revoked canaries
  remain unavailable. The output reports only counts and checks, never secrets.
- CI verifies seeding idempotency, retrieval and role filtering, tenant isolation,
  human approval/compensation, and checkpoint persistence using PostgreSQL.

#### Live Preview verification (2026-12-14)

- The Neon Preview database already contained the full committed fixture before
  this guarded command was added: 30 `acme` documents and 25 `globex`
  documents, with 55 matching chunks. No duplicate bulk insert was performed.
- The `acme` set contains 28 active documents, one deleted canary and one
  revoked canary. Both inactive canaries have zero retrievable active chunks.
- The `agentsphere_app` role reports `bypass_rls=false`; all embeddings are
  pgvector(256). A vector similarity query ranked
  `acme/agent_policy/00` first, and `workflow_operator` sees zero rows for
  the restricted `acme/retention_policy/00` document.
- A live tenant-boundary check returned zero `globex` rows from the `acme`
  context. A separate synthetic validation tenant was used to verify the
  persisted approval `pending → executed → compensated` state, cancelled
  action record, restored usage-limit value, and checkpoint visibility; the
  approval/checkpoint rows were invisible after switching to `acme`.
- The CI PostgreSQL job exercises the actual Python Store/RAG/tool code,
  including two passes over the synthetic dataset, approval separation and
  compensation, and checkpoint isolation.

### 2. Production identity

- Replace production use of self-issued HMAC bearer tokens with a verified
  managed OIDC/JWT integration.
- Validate issuer, audience, signature, expiry, and allowed algorithms using
  provider JWKS; fail closed on key-fetch or claim-validation failures.
- Map verified identity claims to tenant, user, and role using an explicit,
  reviewed claim contract. Never trust a client-supplied role or tenant.
- Keep the current dev-token flow local-only and the HMAC implementation
  available only for isolated tests if needed.
- Add tests for invalid signatures, wrong issuer/audience, expired tokens,
  unknown roles, tenant mismatch, and key rotation.

### 3. Real model provider and controls

- Configure a supported OpenAI-compatible provider using server-only
  environment variables or a secret manager.
- Require a real model name, base URL, API key, bounded timeout/retries,
  token/cost budgets, and an explicit fallback policy.
- Add a separately gated live smoke/evaluation run. Deterministic mock tests
  remain necessary but are not evidence of model quality.

### 4. Streamlit user interface

- `ui/app.py` is a separate Streamlit process; the FastAPI Vercel deployment
  does not serve it.
- Replace the UI's current `/v1/dev/roles` login picker with the same managed
  OIDC login flow as the API. Do not expose tenant/role selection as a way to
  establish identity.
- Deploy the UI as a separate service with private API-to-API connectivity
  where supported, HTTPS, session protections, and server-side secrets.

### 5. Release gates

- Preview: `/healthz` returns 200; `/readyz` validates its actual database;
  auth, domain workflows, and model smoke tests pass.
- Staging: PostgreSQL integration suite, OIDC login/role walkthrough,
  backup/restore drill, concurrency tests, and observability checks pass.
- Production: approved migration, secret-manager configuration, real provider,
  alerting, rollback plan, and owner sign-off.
- Never promote the current mock/SQLite preview to Production.

## Decisions still required

The dedicated Neon AgentSphere project is created in Singapore, and the
branch-scoped preview connection uses the non-admin `agentsphere_app` role.
Still required:
- identity provider/tenant and the authoritative tenant/role claim mapping;
- OpenAI-compatible model provider, endpoint, model, and budget;
- Streamlit hosting target.

The AgentSphere Neon project is isolated from Go Together. Production remains
intentionally blocked: managed OIDC, a real LLM provider, Streamlit hosting,
backup/restore drills, operational sign-off and production secret configuration
are still outstanding.


### Authenticated Preview API smoke test

A safe, disposable API check is available at `scripts/preview_api_smoke.py`.
It uses only the standard library, prompts for a short-lived bearer token with
hidden input (or reads `PREVIEW_BEARER_TOKEN` from the environment), checks
health/readiness and authentication, ingests a uniquely named synthetic
document, verifies authorized retrieval and citation, probes another role's
document visibility when a second role exists, verifies revocation, and
deletes every document it created in a `finally` block. The token and
Authorization header are never printed.

The preferred path is the Terraform-managed Preview secret in
`infra/vercel-preview/`. That stack adopts the existing branch-scoped
`APP_AUTH_SECRET` entry using the Vercel provider's write-only import mode,
generates a new 64-character secret, and updates only the Preview target for
`work/agentsphere-production-readiness`. It does not change Production or
`APP_DATABASE_URL`. Follow
[`infra/vercel-preview/README.md`](../infra/vercel-preview/README.md) to
initialize Terraform, import the existing variable, inspect the plan, and
apply the Preview-only update.

After applying, redeploy the Preview branch so the new environment variable is
included in the deployment. From the repository root, set the matching
secret into the local PowerShell process from the sensitive Terraform output
and run the smoke test:

```powershell
$env:APP_AUTH_SECRET = terraform -chdir=infra/vercel-preview output -raw app_auth_secret
$env:PREVIEW_BASE_URL = "https://YOUR-NEW-PREVIEW-URL.vercel.app"
$env:PREVIEW_MINT_LOCAL_TOKEN = "1"

try {
    python .\scripts\preview_api_smoke.py
}
finally {
    Remove-Item Env:APP_AUTH_SECRET -ErrorAction SilentlyContinue
    Remove-Item Env:PREVIEW_BASE_URL -ErrorAction SilentlyContinue
    Remove-Item Env:PREVIEW_MINT_LOCAL_TOKEN -ErrorAction SilentlyContinue
}
```

The script uses `ai_builder`, not `organization_owner`, and creates a
15-minute token for tenant `acme` with only the `ask` and `docs:write`
scopes needed for this test. It does not mint a token in the deployed app,
expose a login route, change Production settings, or print either secret or
token. The local Terraform state is itself sensitive because it retains the
generated password; it stays under the ignored `.secrets/` directory and
must never be committed or shared.

Alternatively, set `PREVIEW_BEARER_TOKEN` to a separately issued short-lived
token with `docs:write` and `ask` scopes and run the script directly. The
script does not yet validate cross-tenant access using a second tenant
identity or approval/checkpoint compensation; those remain separate release
gates. If cleanup fails, it reports the document ID so it can be removed
through the authenticated API.
