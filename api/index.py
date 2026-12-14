"""Vercel ASGI entrypoint for the AgentSphere deployment.

Vercel's detector requires a statically declared top-level FastAPI instance.
Public previews must not expose local development token-minting routes.
"""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.responses import JSONResponse

# Vercel's FastAPI detector requires this top-level instance.
app = FastAPI(title="AgentSphere API")

os.environ.setdefault("APP_DOMAIN", "agentsphere")
os.environ.setdefault("APP_PROMPT_ENV", "prod")

vercel_env = os.environ.get("VERCEL_ENV")

if vercel_env == "preview":
    # Preview uses synthetic data + the deterministic mock model. The shared
    # engine disables dev-token routes whenever VERCEL_ENV is present.
    os.environ["APP_ENV"] = "preview"
    secret = os.environ.get("APP_AUTH_SECRET", "")
    missing = [] if secret and secret != "dev-only-secret-change-me" else ["APP_AUTH_SECRET (set a unique preview secret)"]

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
    # Production remains fail-closed until real provider credentials and a
    # persistent shared database are configured.
    os.environ["APP_ENV"] = "prod"
    missing: list[str] = []
    if not os.environ.get("APP_AUTH_SECRET") or os.environ.get("APP_AUTH_SECRET") == "dev-only-secret-change-me":
        missing.append("APP_AUTH_SECRET")
    if os.environ.get("APP_LLM_PROVIDER", "mock").lower() == "mock":
        missing.append("APP_LLM_PROVIDER (must be a configured non-mock provider)")

    if missing:

        @app.get("/")
        @app.get("/{path:path}")
        async def production_configuration_required(path: str = ""):
            return JSONResponse(
                status_code=503,
                content={
                    "status": "production_configuration_required",
                    "message": "Production startup is blocked until secure provider configuration is present.",
                    "missing": missing,
                    "path": path,
                },
            )
    else:
        from engine.api import app_factory

        app.mount("/", app_factory())

else:
    from engine.api import app_factory

    app.mount("/", app_factory())
