# AgentSphere production-readiness gate

## Current state

The Vercel Preview deployment is a validation environment only. It uses
synthetic domain data, the deterministic mock LLM provider, and an ephemeral
SQLite database. A successful `/healthz` response proves that the FastAPI
process starts; it does not prove durable storage, production identity, or
production AI connectivity.

The Vercel Production entrypoint now deliberately returns HTTP 503 with a
sanitized blocker list. This is intentional fail-closed behaviour. Supplying
environment variables alone cannot turn the current SQLite/HMAC implementation
into a production service.

## Required engineering work

### 1. Durable PostgreSQL runtime store

- Implement a PostgreSQL backend for every method used by `engine/store.py`.
- Complete migrations for all runtime tables: documents, chunks, AI request
  metadata, audit events, feedback, idempotency, approvals, checkpoints,
  domain entities, domain actions, and the EnterpriseX tables that share the
  engine.
- Reconcile the current pgvector migration with the implementation. The current
  RAG code serializes embeddings as JSON and performs cosine scoring in Python;
  the existing migration declares a pgvector column. Choose and test one
  consistent representation before release.
- Replace SQLite-only SQL constructs (including `json_each`, `rowid`,
  `INSERT OR IGNORE/REPLACE`) with portable or backend-specific operations.
- Define tenant context for PostgreSQL RLS on every transaction/connection.
  Explicit tenant predicates in application SQL are not a substitute for
  validating RLS policies.
- Add integration tests against a real PostgreSQL/pgvector service for
  tenant-isolation, role filtering, idempotency under concurrency, approval
  atomicity, checkpoint resume, and rollback.
- Add managed database backup, restore, migration, connection-pool, and
  connection-limit runbooks.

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

Before wiring managed services, the project owner must select:
- PostgreSQL provider/project and region;
- identity provider/tenant and the authoritative tenant/role claim mapping;
- OpenAI-compatible model provider, endpoint, model, and budget;
- Streamlit hosting target.

No production database, identity tenant, model subscription, or secret has
been created or changed by this readiness-gate change.
