from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_webhook_accepts_event() -> None:
    response = client.post("/webhooks/github", json={"action": "opened"})
    assert response.status_code == 200


def test_webhook_under_limit_is_accepted() -> None:
    for _ in range(3):
        response = client.post("/webhooks/github", json={"action": "opened"})
        assert response.status_code == 200
