# AgentSphere on Vercel

## What this entrypoint fixes

Vercel's Python/FastAPI detector did not find an application entrypoint in the
repository. `api/index.py` now exports the ASGI application as `app`, using
the existing `engine.api.app_factory()`. The shared engine and domain-pack
layout are unchanged.

## Required Vercel environment variables

For the isolated **Preview branch only**, set:

- `APP_AUTH_SECRET`: a long, random server-side secret. Never commit it or use
  the development default.
- `APP_ENV=preview`
- `APP_LLM_PROVIDER=mock` (deterministic test provider; no external API key)
- `APP_DOMAIN=agentsphere`
- `APP_DB_PATH=/tmp/agentsphere-preview.db`

The entrypoint forces `APP_ENV=preview` on Vercel Preview. The shared API
omits development token-minting routes whenever it runs on Vercel, and the
preview seeds synthetic data only. If the unique auth secret is missing, the
function returns HTTP 503 instead of starting with insecure defaults.

For **Production**, the entrypoint forces `APP_ENV=prod` and requires a unique
`APP_AUTH_SECRET` plus a configured non-mock provider
(`APP_LLM_PROVIDER=openai_compat`, base URL, model, and server-side API key).
Production also remains unsuitable until the persistent database limitation
below is resolved. Do not copy preview variables into Production.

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
