# AI Core Engine — one codebase, domain packs

A multi-domain engine for grounded, secure, agentic AI features. **~95% of the code is identical for every project**; a project is a *domain pack* (`domains/<name>/`): schema + roles + tool contracts, the AI-logic function, a synthetic dataset, and 5+ job roles.

**Nine active applications:** `agentsphere` (AgentSphere), `logistics` (RouteSphere), `enterprisex` (EnterpriseX), `tripsphere` (TripSphere), `healthcare`, `ecommerce`, `hr`, `insurance`, and `legal`. The starter packs `learning` and `itsm` have been retired from the active registry; TripSphere takes the fourth slot, leaving nine active applications.

| Shared (never edited per project) | Per domain (`domains/<name>/`) |
|---|---|
| FastAPI backend `engine/api.py` (versioned `/v1`) | `domain.yaml` – entities, ≥5 roles → scopes, tool contracts, synthetic spec |
| Streamlit UI shell `ui/app.py` | `logic.py` – `ai_logic()` (verified facts) + tool implementations (+ compensators) |
| RAG, safety, LLM boundary, multi-agent orchestrator, tool gateway | `data/` – versioned synthetic dataset, golden set, `MANIFEST.json` (provenance) |
| `pytest` suite (parametrized over every domain) | |
| GitHub Actions CI/CD, Marp deck generator, Docker | |

## Quick start (no API key, no network)
```bash
pip install -r requirements-dev.txt
make test
make eval DOMAIN=tripsphere
make demo-ui DOMAIN=tripsphere
make test-domain DOMAIN=tripsphere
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

## Existing platform capabilities
The shared engine provides the FastAPI API, Streamlit UI shell, role-based tool gateway, approval workflow, audit trail, RAG, safety controls, evaluation harness, Docker baseline and GitHub Actions. Domain-specific behavior belongs in domain packs.

## Honest limitations
- The default embedder is a deterministic hashing embedder (lexical, not semantic).
- The runtime store is SQLite. PostgreSQL schema/migrations exist, but the engine does not yet ship a production Postgres store implementation.
- Evaluations use the mock model; they prove pipeline, safety and tool behavior, not LLM quality.
- Auth is HMAC dev tokens; production should front this with an IdP.
- All records and payment references are synthetic. TripSphere is not a live booking or payment platform.
