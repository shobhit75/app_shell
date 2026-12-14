"""Vercel ASGI entrypoint for the AgentSphere deployment.

Vercel exposes preview and production URLs publicly. Never let the engine's
local-development defaults (dev token minting + mock auth secret) run there.
"""
from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.responses import JSONResponse

# Vercel's FastAPI detector requires a statically declared top-level instance.
app = FastAPI(title="AgentSphere API")

# This Vercel project serves the AgentSphere domain pack. Allow an explicit
# project setting to override it, but don't silently serve EnterpriseX.
os.environ.setdefault("APP_DOMAIN", "agentsphere")
os.environ.setdefault("APP_PROMPT_ENV", "prod")

# Vercel preview URLs are publicly reachable too. Force production security
# semantics for both Preview and Production deployments.
if os.environ.get("VERCEL_ENV") in {"preview", "production"}:
    os.environ["APP_ENV"] = "prod"

    missing: list[str] = []
    if not os.environ.get("APP_AUTH_SECRET"):
        missing.append("APP_AUTH_SECRET")
    if os.environ.get("APP_LLM_PROVIDER", "mock").lower() == "mock":
        missing.append("APP_LLM_PROVIDER (must be a configured non-mock provider)")

    if missing:

        @app.get("/")
        @app.get("/{path:path}")
        async def configuration_required(path: str = ""):
            return JSONResponse(
                status_code=503,
                content={
                    "status": "configuration_required",
                    "message": (
                        "AgentSphere's Vercel preview is built, but runtime "
                        "configuration is incomplete. Configure the required "
                        "server-side environment variables before using it."
                    ),
                    "missing": missing,
                    "path": path,
                },
            )
    else:
        from engine.api import app_factory

        app.mount("/", app_factory())
else:
    # Local execution remains compatible with the repository's normal settings.
    from engine.api import app_factory

    app.mount("/", app_factory())
