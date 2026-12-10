from fastapi.testclient import TestClient
from app.main import app


def test_root_endpoint():
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["health"] == "/api/v1/health"


def test_health_endpoint_shape():
    client = TestClient(app)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in {"healthy", "degraded"}
    assert "postgresql" in body["services"]
    assert "qdrant" in body["services"]
    assert "tesseract_ocr" in body["services"]
    assert "llm_provider" in body["services"]
