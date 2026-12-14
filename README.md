# AI Core Engine — one codebase, domain packs

A multi-domain engine for grounded, secure, agentic AI features. **~95% of the code is identical for every project**;
a project is a *domain pack* (`domains/<name>/`): schema + roles + tool contracts, the AI-logic function, a synthetic
dataset, and 5+ job roles. Ten packs ship: `enterprisex` (purchase-to-pay ERP workflow plus double-entry ledger capstone), `agentsphere` (multi-tenant AI agent governance, prompt approvals, and usage limits), `learning` (adaptive learning
agent: BKT mastery tracing, SM-2 spaced repetition, next-best-activity), `healthcare`, `ecommerce`, `hr`, `logistics` (RouteSphere),
`insurance`, `legal`, `itsm`.

| Shared (never edited per project) | Per domain (`domains/<name>/`) |
|---|---|
| FastAPI backend `engine/api.py` (versioned `/v1`) | `domain.yaml` – entities, **≥5 roles → scopes**, tool contracts, synthetic spec |
| Streamlit UI shell `ui/app.py` | `logic.py` – `ai_logic()` (verified facts) + tool implementations (+ compensators) |
| RAG, safety, LLM boundary, multi-agent orchestrator, tool gateway | `data/` – versioned synthetic dataset, golden set, `MANIFEST.json` (provenance) |
| `pytest` suite (parametrized over every domain) | |
| GitHub Actions CI/CD, Marp deck generator, Docker | |

## Quick start (no API key, no network)
```bash
pip install -r requirements-dev.txt
make test                       # full suite across all domain packs, mock model
make eval DOMAIN=learning       # golden-set evaluation + thresholds (exit 1 on failure)
make demo-ui DOMAIN=learning    # Streamlit, single process, mock model  -> http://localhost:8501
make test-domain DOMAIN=logistics # RouteSphere regression tests
make demo-ui DOMAIN=logistics   # RouteSphere in the shared shell
make run-api DOMAIN=enterprisex     # FastAPI -> http://localhost:8000/docs
python -m pytest -q tests/test_enterprisex_p2p.py  # purchase-to-pay workflow
make deck DOMAIN=enterprisex        # Marp PDF in reports/ (needs Node)
docker compose up --build       # API + UI, non-root, isolated networks (DOMAIN via APP_DOMAIN)
```
Use a real model by setting `APP_LLM_PROVIDER=openai_compat`, `APP_LLM_BASE_URL`, `APP_LLM_MODEL`, `APP_LLM_API_KEY`
(any OpenAI-compatible endpoint: hosted, Ollama, vLLM, LM Studio). The key stays server-side. See `.env.example`.

## Create a new project (the 5% that changes)
See [docs/NEW_DOMAIN.md](docs/NEW_DOMAIN.md): copy a pack, edit `domain.yaml` + `logic.py`, run `make data`, `make test`.

## How the requirements are met
| Assessment | Where |
|---|---|
| 1 Assistant UX (streaming, cancel, history, sources, feedback/correction) | `ui/app.py`, `/v1/ask/stream`, `/v1/ask/{id}/cancel`, `/v1/feedback` |
| 2 LLM API layer (provider-agnostic, versioned prompts, retries, limits, metadata only) | `engine/llm.py`, `engine/prompts.py`, `prompts/`, `ai_requests` table |
| 3 Embeddings & retrieval (tenant/role/retention, reindex, isolation proof) | `engine/rag.py`, `migrations/pg/001_ai_schema.sql`, `tests/test_engine.py` |
| 4 AI security (injection, redaction, allowlists, human approval, audit) | `engine/safety.py`, `engine/tools.py`, [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) |
| 5 Python data pipeline (typed, dedupe, resumable, dead-letter, provenance) | `engine/pipeline.py`, `domains/*/data/MANIFEST.json` |
| 6 Separately deployable FastAPI service (health/ready, limits, degradation, metrics) | `engine/api.py`, `engine/runtime.py`, `Dockerfile` |
| 7 Agent workflow (typed state, bounded, checkpoint, HITL, idempotency) | `engine/agent.py`, `engine/multiagent.py` ([multi-agent design](docs/ARCHITECTURE.md#multi-agent-orchestration)) |
| 8 Tools/MCP (schemas, read vs write, approvals, compensation) | `engine/tools.py` (`/v1/tools` = MCP-style manifest) |
| 9 Containers & config (non-root, health, limits, mock provider, kill switches) | `Dockerfile`, `docker-compose.yml`, `.env.example` |
| 10 Versioned prompts, PR review, eval command, rollback | `prompts/registry.yaml`, `CODEOWNERS`, PR template, `make eval-compare`, [docs/RUNBOOK.md](docs/RUNBOOK.md) |
| 11 CI/CD quality gates | `.github/workflows/ci.yml`, `eval/thresholds.yaml` |
| 12 Evaluation harness (golden set, metrics, human-review CSV) | `engine/evalharness.py`, `domains/*/data/golden.jsonl` |
| 13 API docs (OpenAPI, tool schemas, sequence diagram) | `docs/contracts/<domain>/`, [docs/API.md](docs/API.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| 14 Observability & budgets | `/metrics`, `/v1/ops/budget`, `engine/obs.py` |
| 15 Incident exercise | `scripts/incident_drill.py` → [docs/INCIDENT_REPORT.md](docs/INCIDENT_REPORT.md) |
| ERP purchase-to-pay (PO approval, goods receipt, three-way match, stock + journal posting) | `domains/enterprisex/p2p.py`, `/v1/erp/*`, [docs/p2p-workflow.md](docs/p2p-workflow.md) |
| AgentSphere governance (tenant-scoped agents, prompt publication approvals, tool allowlists, usage limits, compensation) | `domains/agentsphere/logic.py`, `/v1/tools`, `/v1/approvals`, [docs/agentsphere-workflow.md](docs/agentsphere-workflow.md) |
| RouteSphere logistics workflows (shipments, dispatch, assignment, simulated GPS, warehouse scans, delivery references, fleet and route planning) | `domains/logistics/`, `tests/test_logistics_routesphere.py`, [docs/routesphere.md](docs/routesphere.md) |
| Capstone (concurrent transfers, duplicate webhooks, failed settlement, reversal) | `domains/enterprisex/logic.py`, `tests/test_capstone.py` |

## Honest limitations
- The default embedder is a **deterministic hashing embedder** (lexical, not semantic) so tests/CI/demos need no network.
  Retrieval quality numbers therefore look better than they would on messy real text. Plug in a real embedding model in
  `engine/embeddings.py` and bump `APP_EMBED_VERSION` (then `POST /v1/reindex`).
- The runtime store is SQLite. `migrations/pg/001_ai_schema.sql` is the pgvector + row-level-security production schema,
  mirrored by CI against a real pgvector container; the engine does not yet ship a Postgres store implementation.
- Evaluations use the mock model (deterministic). They prove pipeline, safety and tool behaviour, **not** the quality of any
  particular LLM. The optional `live-smoke` CI job exists for that and is separately gated.
- Auth is HMAC dev tokens; production should front this with your IdP (the `Principal` boundary is the only integration point).
- The agent graph is a small dependency-free state machine with LangGraph-equivalent semantics, not LangGraph itself.
- All data is synthetic.
- Vercel serves the FastAPI API through `api/index.py`; it does not host the Streamlit UI. Demo mode uses mock inference and ephemeral SQLite state, so it is not a durable production deployment.
