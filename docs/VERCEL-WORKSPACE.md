# Vercel-hosted browser workspace

## Deployment shape

This repository keeps one FastAPI application as the API and application host. The browser UI is plain static HTML, CSS and JavaScript under `public/`. The FastAPI app mounts `public/` at the root after registering its API and documentation routes:

- Vercel serves the static frontend files through its CDN.
- FastAPI handles `/` (serving the `public/index.html` entrypoint), `/healthz`, `/readyz`, `/docs`, `/openapi.json` and the `/v1/*` endpoints.
- Static assets live under `public/assets/` and are mounted at `/assets`; Vercel can serve these files through its CDN.
- The asset mount is registered last and is narrow, so unknown API paths still return the normal FastAPI 404 rather than a static-files 405.
- The frontend calls `/v1/*` on the same origin, avoiding a separate frontend deployment and browser CORS configuration.

The FastAPI runtime is pinned to Python 3.12 by `.python-version`.

## Local run

From the repository root:

```bash
python -m pip install -r requirements.txt
uvicorn api.index:app --reload
```

Open `http://127.0.0.1:8000/`. Use the domain's demo role login only in a development environment.

## Domain-pack behavior

`GET /v1/apps` returns the nine installed packs and marks the domain configured in the current runtime. This endpoint is a catalogue, not a domain switch. The FastAPI app loads one active pack when the runtime starts. Configure `APP_DOMAIN` and deploy a domain-specific instance to run another pack.

The catalogue is therefore explicit: one pack is active on this deployment; the other eight are installed but are not separately running here.

## Authentication and production readiness

The sign-in panel uses `/v1/dev/roles` and `/v1/dev/token` only while development authentication is enabled. In a production environment, the API intentionally removes these development routes. A production identity provider and a server-side token/session exchange must be integrated before enabling real users.

Vercel team SSO is an additional deployment-access gate. It is not a replacement for tenant authentication, role authorization or the production identity provider.

The repository's defaults include a mock LLM provider and an in-memory SQLite store. Review and set these server-side environment variables before relying on the deployment for real business data:

- `APP_ENV` — use the production mode only after the production auth and model configuration are ready.
- `APP_DOMAIN` — select the single domain pack loaded by this deployment.
- `APP_DB_PATH` — the default `:memory:` store is not durable across serverless instances or cold starts. Use a durable production database adapter before storing real records.
- `APP_LLM_PROVIDER`, `APP_LLM_BASE_URL`, `APP_LLM_MODEL`, `APP_LLM_API_KEY` — select a real model provider only when credentials and provider access are configured. Keep API keys server-side; never expose them as `NEXT_PUBLIC_*` or browser variables.
- `APP_AUTH_SECRET` — set a strong secret for production token signing.

The frontend labels the configured provider and warns that the active deployment is a demo/runtime baseline when it detects the mock provider. Do not use synthetic sample data as real business data.
