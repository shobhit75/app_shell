from fastapi.testclient import TestClient

from conftest import make_rt
from engine.api import create_app


def test_root_serves_api_landing_page(domain):
    client = TestClient(create_app(runtime=make_rt(domain)))

    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "AI Core Engine" in response.text
    assert "/docs" in response.text
    assert "/healthz" in response.text
