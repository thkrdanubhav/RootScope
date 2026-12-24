from fastapi.testclient import TestClient

from backend.app.main import app


def test_health_reports_running_service():
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"service": "RootScope", "status": "ok"}
