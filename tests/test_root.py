from fastapi.testclient import TestClient

from conftest import make_rt
from engine.api import create_app


def client_for(domain):
    return TestClient(create_app(runtime=make_rt(domain)))


def test_root_serves_vercel_workspace(domain):
    client = client_for(domain)

    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "AI Core Engine" in response.text
    assert "/assets/app.js" in response.text
    assert "/assets/styles.css" in response.text
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/assets/styles.css").status_code == 200
    assert client.get("/healthz").json()["status"] == "ok"
    assert client.get("/docs").status_code == 200
    # A narrow static mount must not turn unknown POST API routes into 405.
    assert client.post("/v1/unknown-route", json={}).status_code == 404


def test_public_catalog_lists_installed_domains_and_marks_active(domain):
    client = client_for(domain)

    response = client.get("/v1/apps")

    assert response.status_code == 200
    payload = response.json()
    names = [app["name"] for app in payload["apps"]]
    assert names == [
        "agentsphere", "logistics", "enterprisex", "tripsphere", "insurecore",
        "ecommerce", "hr", "healthcare", "legal",
    ]
    assert payload["active_domain"] == domain
    assert [app["name"] for app in payload["apps"] if app["active"]] == [domain]
