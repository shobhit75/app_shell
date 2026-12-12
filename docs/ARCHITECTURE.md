# Architecture

```
            ┌────────────── Streamlit shell (ui/app.py) ──────────────┐
            │  tabs: Assistant · Agent · Records · Approvals · Audit   │
            └───────────────────────────┬─────────────────────────────┘
                                        │ HTTPS + Bearer token (tenant, user, role → scopes server-side)
┌───────────────────────────────────────▼───────────────────────────────────────┐
│ FastAPI /v1  (engine/api.py)  correlation-id · rate limit · safe errors        │
│  ask / ask-stream / feedback │ agent runs │ approvals │ documents │ audit/ops  │
├──────────────┬──────────────┬───────────┬──────────────┬───────────────────────┤
│ AskService   │ AgentRunner  │ ToolGate- │ RagIndex     │ LLMService            │
│ guard→retrieve│ guard→retrieve│ way       │ ingest/chunk │ provider boundary,    │
│ →quarantine  │ →plan→act→   │ allowlist,│ embed/filter │ retries, timeout,     │
│ →redact→LLM  │ validate→    │ schemas,  │ reindex/     │ fallback, budgets,    │
│ →sanitize    │ approval→    │ approvals,│ purge        │ metadata-only logging │
│ →cite        │ respond      │ compensate│              │                       │
├──────────────┴──────────────┴───────────┴──────────────┴───────────────────────┤
│ Store (SQLite runtime / pgvector schema in migrations/pg)                       │
└──────────────────────────────────────────────────────────────────────────────────┘
        domain pack plugs in here:  domain.yaml (roles, tools, schemas) + logic.py (ai_logic, tool impls)
```

## Request flow: user → retrieval/planning → tool → validation/approval → response
```mermaid
sequenceDiagram
  participant U as User
  participant API as FastAPI
  participant G as Guard
  participant R as RAG (tenant+role filter)
  participant L as LLM (planner / answerer)
  participant T as Tool gateway
  participant H as Human approver
  U->>API: POST /v1/agent/runs (token, Idempotency-Key)
  API->>G: injection scan, length limits
  G-->>API: blocked → escalate + audit (model never called)
  API->>R: retrieve(tenant, role) excluding deleted/revoked/expired
  R-->>API: evidence (injected evidence quarantined, PII redacted)
  API->>L: plan(tools visible to this role only)
  L-->>API: {tool, args}
  API->>T: re-validate name, scope, JSON schema
  alt read tool
    T-->>API: validated output (also injection-scanned)
  else write tool
    T-->>API: approval created (pending) – nothing changed
    H->>T: approve (different person, tools:approve)
    T->>T: execute once (idempotent on approval id) + audit who/what
  end
  API->>L: answer from evidence (versioned prompt)
  API-->>U: sanitized answer + citations + confidence + "AI-generated" label + verified facts
```

## Key design decisions
- **Authorization happens in code, not in the prompt.** Tenant, role and scope filters are SQL `WHERE` clauses and gateway checks;
  the model never sees data the caller cannot, and never chooses its own permissions.
- **Generated vs verified is explicit.** `answer` is labelled model output; `verified_facts` come from deterministic
  `ai_logic()` over authorized records.
- **Graceful degradation.** Model outage → fallback provider → records-only answer. `ai_enabled=false` / `agent_enabled=false` are kill switches; `/v1/records` never depends on AI.
- **Exactly-once writes.** The approval id is the idempotency key; decisions run inside one transaction; domain tools are written to be state-machine guarded.
