from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root():
    response = client.get("/")

    assert response.status_code == 200

    assert response.json() == {
        "message": "Welcome to PARADOX X API",
        "status": "running"
    }


def test_health():
    response = client.get("/api/v1/health")

    assert response.status_code == 200

    assert response.json() == {
        "status": "ok",
        "version": "1.0.0"
    }
def test_app_exception():
    response = client.get("/api/v1/test-error")

    assert response.status_code == 404

    assert response.json() == {
        "error": {
            "code": "NOT_FOUND",
            "message": "Test error",
            "details": None
        }
    }