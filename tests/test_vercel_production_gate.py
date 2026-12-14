"""The AgentSphere Vercel production entrypoint must fail closed until readiness gates pass."""
import runpy

from fastapi.testclient import TestClient


def test_vercel_production_entrypoint_is_fail_closed(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("APP_DOMAIN", "enterprisex")
    monkeypatch.setenv("APP_PROMPT_ENV", "ci")
    monkeypatch.setenv("APP_AUTH_SECRET", "test-only-not-a-real-secret")
    monkeypatch.setenv("APP_LLM_PROVIDER", "openai_compat")
    monkeypatch.setenv("APP_LLM_API_KEY", "test-only-not-a-real-key")

    namespace = runpy.run_path("api/index.py")
    client = TestClient(namespace["app"])

    response = client.get("/healthz")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "production_not_ready"
    assert any("PostgreSQL runtime-store" in item for item in body["blockers"])
    assert any("OIDC" in item for item in body["blockers"])
    assert "test-only-not-a-real-key" not in response.text
    assert "test-only-not-a-real-secret" not in response.text
