# AI Core Engine — one codebase, domain packs

A multi-domain engine for grounded, secure, agentic AI features. **~95% of the code is identical for every project**; a project is a *domain pack* (`domains/<name>/`): schema + roles + tool contracts, the AI-logic function, a synthetic dataset, and 5+ job roles.

**Nine active applications, in order:** `agentsphere` (AgentSphere), `logistics` (RouteSphere), `enterprisex` (EnterpriseX), `tripsphere` (TripSphere), `insurecore` (InsureCore), `ecommerce`, `hr`, `healthcare`, and `legal`. The former `insurance` pack has been upgraded and renamed `insurecore` for slot five. Healthcare remains active in slot eight. The starter packs `learning` and `itsm` remain retired.

| Shared (never edited per project) | Per domain (`domains/<name>/`) |
|---|---|
| FastAPI backend `engine/api.py` (versioned `/v1`) | `domain.yaml` – entities, ≥5 roles → scopes, tool contracts, synthetic spec |
| Vercel browser workspace `public/` + optional Streamlit developer shell `ui/app.py` | `logic.py` – `ai_logic()` (verified facts) + tool implementations (+ compensators) |
| RAG, safety, LLM boundary, multi-agent orchestrator, tool gateway | `data/` – versioned synthetic dataset, golden set, `MANIFEST.json` (provenance) |
| `pytest` suite (parametrized over every domain) | |
| GitHub Actions CI/CD, Marp deck generator, Docker | |

## Netlify static browser workspace

The browser workspace is a static HTML/CSS/JavaScript site under `public/`; `netlify.toml` publishes that directory to Netlify. The interactive UI calls the versioned FastAPI API using same-origin `/v1` paths. Netlify hosts the static frontend, but the Python API in `engine/api.py` must run on a separate Python-capable service and be connected with a Netlify `/v1/*` proxy rewrite before sign-in and workspace actions can work. A static-only Netlify deploy is therefore a frontend deployment, not a complete application deployment.

- `/` — responsive workspace and domain-pack catalogue.
- `/v1/apps` — installed domain packs, with the active runtime clearly marked.
- `/v1/dev/roles` and `/v1/dev/token` — demo role sign-in only when development auth is enabled.
- `/docs`, `/healthz`, `/readyz` — API documentation and health checks.

The deployment runs **one active domain per FastAPI runtime**. Other packs appear in the catalogue as installed, not as separately running applications. Set `APP_DOMAIN` for a domain-specific deployment. The UI never pretends that selecting a catalogue tile switches the server runtime.

See [Netlify workspace deployment and security notes](docs/NETLIFY-WORKSPACE.md). The Streamlit shell remains available for local development; it is not the hosted browser frontend.

## Quick start (no API key, no network)
```bash
pip install -r requirements-dev.txt
make test
make eval DOMAIN=tripsphere
make demo-ui DOMAIN=tripsphere
make test-domain DOMAIN=tripsphere
make eval DOMAIN=insurecore
make demo-ui DOMAIN=insurecore
make test-domain DOMAIN=insurecore
make run-api DOMAIN=tripsphere
docker compose up --build
```
Use a real model by setting `APP_LLM_PROVIDER=openai_compat`, `APP_LLM_BASE_URL`, `APP_LLM_MODEL`, `APP_LLM_API_KEY` (any OpenAI-compatible endpoint: hosted, Ollama, vLLM, LM Studio). The key stays server-side. See `.env.example`.

## TripSphere workflow
TripSphere is the fourth application on the shared shell. It currently provides synthetic property search, room-type discovery, date-overlap availability checks, 15-minute inventory holds, reservation confirmation against a simulated sandbox payment result, cancellation, and sandbox refunds. Traveler ownership is enforced by the domain tools. It deliberately labels payments and inventory as synthetic; no real hotel provider, payment processor, email or maps service is connected.

| TripSphere assessment | Current implementation/evidence |
|---|---|
| 01 Travel frontend | Shared Streamlit shell; property and room discovery through domain tools |
| 02 Booking backend APIs | Search, availability, hold, confirmation, cancellation, refund and reservation lookup tools |
| 03 Reservation database | Tenant-scoped entities in shared SQLite runtime store; PostgreSQL migration/production persistence remains future work |
| 04 Booking security | Traveler ownership checks; staff roles and approval-gated writes |
| 05 Python pricing engine | Integer-paise room rates and date-based totals; tax/rate-plan engine is not yet implemented |
| 06 FastAPI search/recommendation | Shared versioned FastAPI tool and record APIs; ranking/recommendation service remains future work |
| 07 Reservation consistency | Serialized SQLite transactions, overlapping-date inventory checks, expiring holds |
| 08 Travel integrations | Sandbox payment outcome only; live payment, map, email and hotel provider adapters remain future work |
| 09 Docker travel stack | Shared Docker/Compose baseline; TripSphere-specific service topology and worker are not yet implemented |
| 10 Git collaboration | Feature branch and reviewed pull request |
| 11 Travel CI/CD | Shared GitHub Actions pipeline; TripSphere-specific evidence pending |
| 12 Reservation testing | Regression tests for ownership, overlap, payment failure and lifecycle |
| 13 Travel API documentation | Tool schemas exported through the shared API; dedicated Postman collection pending |
| 14 Production deployment | Shared API deployment only; public travel UI, HTTPS, durable DB and backups not yet verified |
| 15 Incident simulation | Double-booking and payment-failure cases represented in tests; full RCA drill pending |


## InsureCore — application 5

InsureCore replaces the former generic `insurance` pack. It is built on the shared domain-pack engine and follows the Project 12 handbook's policy, underwriting and claims scope. The six Project 12 business roles are policyholder, insurance agent, underwriter, claims officer, finance officer and administrator; a supplemental read-only `compliance_auditor` persona supports least-privilege review. InsureCore includes versioned Decimal premium estimates in integer paise, policy issue/renewal/endorsement, policy-eligible claim submission, evidence metadata, claim assessment, appeals and approval-gated sandbox settlement.

The claims analytics service is a separate internal FastAPI app:
```bash
APP_INSURECORE_ANALYTICS_TOKEN=<secret> uvicorn domains.insurecore.analytics_api:app --host 0.0.0.0 --port 8001
```
It requires `X-Analytics-Token` on `POST /v1/analytics/claims`, limits batches to 5,000 events and reports operational indicators only. It does not decide coverage, fraud, underwriting or payment.

| Handbook assessment | Current evidence and remaining gap |
|---|---|
| 01 Insurance frontend | Available through the shared Streamlit shell; dedicated Next.js policyholder/agent/underwriter/claims/admin portals remain pending. |
| 02 Insurance backend APIs | Shared FastAPI domain tools cover quotes/rating, policies, endorsements, renewals, claims, evidence, assessment, appeals and settlement. The handbook's separate Express REST layer remains pending. |
| 03 Insurance database | Tenant-scoped records and transactions use the shared SQLite store. PostgreSQL schema/migrations and a production Postgres adapter remain pending for InsureCore. |
| 04 Insurance access security | Server-side role/scope checks, policyholder ownership checks and approval-gated writes are implemented. Production IdP/session lifecycle and real document permissions remain pending. |
| 05 Python premium and eligibility engine | Decimal-based, versioned premium estimate, bounded inputs and policy-period/coverage/exclusion eligibility checks are implemented. Pricing rules are illustrative, not actuarial advice. |
| 06 FastAPI claims analytics | Separate token-protected FastAPI service reports claim volume, processing time and evidence/settlement/chronology anomalies. Indicators are not automated underwriting decisions. |
| 07 Claims workflow engine | Claim submission, evidence gate, assessment, appeal, settlement and compensation paths are implemented on the shared transactional store. |
| 08 Insurance integrations | Synthetic sandbox evidence references only. Real object storage, identity verification, payment and email/SMS adapters plus webhook-signature/retry testing remain pending. |
| 09 Docker insurance stack | Shared Docker/Compose baseline exists; dedicated analytics worker, PostgreSQL and Redis service topology remains pending. |
| 10 Git change governance | Changes are isolated in a feature branch and reviewed through a PR; protected-branch/rating-rule governance needs repository policy configuration. |
| 11 Insurance CI/CD | InsureCore is added to the domain test/evaluation and deck matrices; workflow run evidence is pending. |
| 12 Claims and policy testing | Tests cover Decimal rating, invalid inputs, policyholder ownership, policy dates/coverage, missing evidence, duplicate settlement and analytics indicators. Full concurrency and payout retry tests remain to be added. |
| 13 Insurance API documentation | Shared API OpenAPI snapshot, analytics OpenAPI, MCP tool manifest and starter Postman collection are committed; expand the Postman scenarios to cover every assessment. |
| 14 Insurance deployment | No InsureCore production deployment, durable document store, encrypted backup or restore drill is claimed. |
| 15 Insurance incident simulation | Duplicate-settlement and validation regression cases are covered by tests; a full incident/RCA exercise remains pending. |

**Scope boundary:** all sample customers, policies, claims and evidence are synthetic. A settlement is only a sandbox state transition, not a funds transfer. This implementation is an engineering assessment baseline, not an insurance-compliance certification or production-ready insurer platform.

## Existing platform capabilities
The shared engine provides the FastAPI API, Streamlit UI shell, role-based tool gateway, approval workflow, audit trail, RAG, safety controls, evaluation harness, Docker baseline and GitHub Actions. Domain-specific behavior belongs in domain packs.

## Honest limitations
- The default embedder is a deterministic hashing embedder (lexical, not semantic).
- The runtime store is SQLite. PostgreSQL schema/migrations exist, but the engine does not yet ship a production Postgres store implementation.
- Evaluations use the mock model; they prove pipeline, safety and tool behavior, not LLM quality.
- Auth is HMAC dev tokens; production should front this with an IdP.
- All records and payment references are synthetic. TripSphere is not a live booking or payment platform; InsureCore settlements and evidence references are sandbox-only.
