from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_webhook_accepts_event() -> None:
    response = client.post("/webhooks/github", json={"action": "opened"})
    assert response.status_code == 200
