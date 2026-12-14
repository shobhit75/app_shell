# AgentSphere on Vercel

## What this entrypoint fixes

Vercel's Python/FastAPI detector did not find an application entrypoint in the
repository. `api/index.py` now exports the ASGI application as `app`, using
the existing `engine.api.app_factory()`. The shared engine and domain-pack
layout are unchanged.

## Required Vercel environment variables

Set these as **Preview** variables for the AgentSphere project before expecting
API requests to work:

- `APP_AUTH_SECRET`: a long, random server-side secret. Never commit it or use
  the development default.
- `APP_LLM_PROVIDER`: a supported non-mock provider (currently
  `openai_compat`).
- `APP_LLM_BASE_URL`, `APP_LLM_MODEL`, and `APP_LLM_API_KEY`: values for
  that provider. Keep the API key server-side.
- `APP_DOMAIN=agentsphere`
- `APP_PROMPT_ENV=prod`

The entrypoint forces `APP_ENV=prod` on Vercel Preview and Production so that
the development token-minting endpoints are not exposed on public deployment
URLs. If the auth secret or non-mock provider is missing, the function returns
HTTP 503 with a configuration checklist instead of starting with insecure
development defaults.

## Important deployment limitation

This repository's current runtime store is SQLite (the README explicitly says
the Postgres schema exists, but a Postgres runtime-store implementation does
not yet ship). Vercel serverless function filesystems and process memory are
not durable/shared storage. Therefore this change is for **preview/build
validation only**. Do not promote this deployment to production or use it for
real tenant data until a persistent shared database store is implemented and
configured, and the API's stateful workflows are tested against it.

The Streamlit UI in `ui/app.py` is not served by this FastAPI entrypoint; it
requires a separate compatible hosting target.

## Validation

1. Open the Vercel Preview deployment generated from
   `fix/agentsphere-vercel-entrypoint`.
2. Confirm the build completes and `/healthz` returns 200 once the required
   preview environment variables are configured.
3. Without the required variables, confirm the function returns the deliberate
   503 configuration response (not a development-token endpoint).
4. Keep Production untouched. Do not merge/promote until persistent storage
   and the remaining production readiness work are complete.
