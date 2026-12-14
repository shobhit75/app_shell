"""Thin API client used by the Streamlit shell.

In-process mode mounts FastAPI through ASGI so Streamlit Cloud does not need a
separately hosted API. APP_* values in Streamlit secrets are copied into the
process environment before the engine is initialized.
"""
from __future__ import annotations

import json
import os
from typing import Iterator

import httpx


def _load_streamlit_settings() -> None:
    """Expose APP_* Streamlit secrets to the shared engine configuration."""
    try:
        import streamlit as st

        for key, value in st.secrets.items():
            if key.startswith("APP_") and key not in os.environ:
                os.environ[key] = str(value)
    except Exception:
        # Local runs may not have a secrets.toml; environment variables remain valid.
        pass


def make_client() -> httpx.Client:
    _load_streamlit_settings()
    in_process = os.environ.get("APP_UI_INPROC", "0").strip().lower() in {
        "1", "true", "yes", "on"
    }
    if in_process:
        from fastapi.testclient import TestClient

        from engine.api import app_factory

        return TestClient(app_factory())  # type: ignore[return-value]
    return httpx.Client(
        base_url=os.environ.get("APP_API_URL", "http://localhost:8000"),
        timeout=30,
    )


def login(c, tenant: str, user: str, role: str) -> dict:
    r = c.post("/v1/dev/token", json={"tenant_id": tenant, "user_id": user, "role": role})
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["token"]}


def parse_sse(lines: Iterator[str]) -> Iterator[tuple[str, dict]]:
    event = None
    for line in lines:
        if line.startswith("event: "):
            event = line[7:].strip()
        elif line.startswith("data: ") and event:
            yield event, json.loads(line[6:])
            event = None


def stream_ask(c, headers: dict, question: str) -> Iterator[tuple[str, dict]]:
    with c.stream("POST", "/v1/ask/stream", json={"question": question}, headers=headers) as r:
        if r.status_code != 200:
            yield "error", {"status": r.status_code, "body": r.read().decode()[:300]}
            return
        yield from parse_sse(r.iter_lines())
