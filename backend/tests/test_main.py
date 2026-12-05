from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root():
    response = client.get("/")

    assert response.status_code == 200

    assert response.json() == {
        "message": "Welcome to PARADOX X API",
        "status": "running",
        "dashboard": "/dashboard"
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


def test_dashboard_summary():
    r = client.get("/api/v1/dashboard/summary")
    assert r.status_code == 200
    assert r.json()["materials_total"] == 12


def test_dashboard_inventory_and_events():
    assert client.get("/api/v1/dashboard/inventory").json()["total"] == 12
    assert client.get("/api/v1/dashboard/events").status_code == 200


def test_saved_decision_not_found():
    r = client.get("/api/v1/dashboard/decision/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"
