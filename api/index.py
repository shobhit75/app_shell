"""Vercel ASGI entrypoint for the AgentSphere deployment.

Vercel's detector requires a statically declared top-level FastAPI instance.
Public previews must not expose local development token-minting routes.
Production is deliberately fail-closed until durable storage and real identity
integration exist; setting secrets alone must not silently enable production.
"""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.responses import JSONResponse

# Vercel's FastAPI detector requires this top-level instance.
app = FastAPI(title="AgentSphere API", docs_url=None, redoc_url=None, openapi_url=None)

os.environ.setdefault("APP_DOMAIN", "agentsphere")
os.environ.setdefault("APP_PROMPT_ENV", "prod")

vercel_env = os.environ.get("VERCEL_ENV")

if vercel_env == "preview":
    # Preview uses synthetic data + deterministic mock model. The shared API
    # disables dev-token routes whenever VERCEL_ENV is present.
    os.environ["APP_ENV"] = "preview"
    secret = os.environ.get("APP_AUTH_SECRET", "")
    missing = [] if secret and secret != "dev-only-secret-change-me" else [
        "APP_AUTH_SECRET (set a unique branch-scoped preview secret)"
    ]

    if missing:

        @app.get("/")
        @app.get("/{path:path}")
        async def configuration_required(path: str = ""):
            return JSONResponse(
                status_code=503,
                content={
                    "status": "configuration_required",
                    "message": "Set the branch-scoped preview authentication secret before using AgentSphere.",
                    "missing": missing,
                    "path": path,
                },
            )
    else:
        from engine.api import app_factory

        app.mount("/", app_factory())

elif vercel_env == "production":
    # Do not start the SQLite/HMAC implementation as a production service.
    # These are implementation blockers, not environment variables to invent.
    os.environ["APP_ENV"] = "prod"
    blockers = [
        "Managed OIDC identity verification and reviewed tenant/role claim mapping are not implemented (current auth is HMAC)",
        "Production backup, restore, migration, connection-limit, and incident-recovery drills are not verified",
    ]
    if not os.environ.get("APP_DATABASE_URL"):
        blockers.append("APP_DATABASE_URL is not configured")
    if os.environ.get("APP_LLM_PROVIDER", "mock").lower() == "mock":
        blockers.append("APP_LLM_PROVIDER must be a configured non-mock provider")
    if not os.environ.get("APP_LLM_API_KEY"):
        blockers.append("APP_LLM_API_KEY is not configured")
    if not os.environ.get("APP_AUTH_SECRET") or os.environ.get("APP_AUTH_SECRET") == "dev-only-secret-change-me":
        blockers.append("APP_AUTH_SECRET must be a unique production secret")

    @app.get("/")
    @app.get("/{path:path}")
    async def production_not_ready(path: str = ""):
        return JSONResponse(
            status_code=503,
            content={
                "status": "production_not_ready",
                "message": "AgentSphere production is intentionally blocked until every production-readiness item is implemented and verified.",
                "blockers": blockers,
                "path": path,
            },
        )

else:
    from engine.api import app_factory

    app.mount("/", app_factory())
