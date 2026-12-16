# Netlify workspace deployment

## Frontend

Netlify publishes the static browser workspace from `public/` using the repository-root `netlify.toml`. Import this public repository into Netlify and use the `main` branch:

`https://github.com/shobhit75/app_shell`

No frontend build command is required; the committed HTML, CSS, JavaScript and favicon are already deployable static assets.

## API requirement

The frontend requests `/v1/*` and health endpoints from the same origin. The backend is Python FastAPI (`engine/api.py`) and is not included as a Netlify static asset or a Netlify Functions implementation. A static-only deploy will render the UI but API-dependent features (role loading, sign-in, records, assistant, agent actions, approvals and audit) will not work until the API is deployed to a Python-capable service.

Once a public API origin is available, add Netlify rewrite rules for `/v1/*`, `/healthz` and `/readyz` to that origin. Keep the browser requests same-origin through those rewrites; do not put API keys or auth signing secrets in client-side files.

## Safe demo boundary

The repository defaults to a mock model and synthetic domain data. Do not use real customer data on a static-only deployment. Before production use, configure a durable database, production identity provider, non-default auth secret, live model provider and operational backups on the API service.
