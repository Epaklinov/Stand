from fastapi.testclient import TestClient

from app.main import app


def test_health_and_simulator_flow() -> None:
    with TestClient(app) as client:
        assert client.get("/health").json()["ok"] is True
        assert client.get("/status").json()["connected"] is False
        connected = client.post("/connect")
        assert connected.status_code == 200
        assert connected.json()["connected"] is True
        throttle = client.post("/throttle", json={"value": 35})
        assert throttle.status_code == 200
        assert client.post("/stop").status_code == 200


def test_rejects_out_of_range_throttle() -> None:
    with TestClient(app) as client:
        client.post("/connect")
        response = client.post("/throttle", json={"value": 120})
        assert response.status_code == 422


def test_manual_session_logs_and_stops() -> None:
    with TestClient(app) as client:
        assert client.post("/connect").status_code == 200
        started = client.post("/test/start", json={"mode": "manual"})
        assert started.status_code == 200
        assert started.json()["active_test_id"]
        assert client.post("/throttle", json={"value": 25}).status_code == 200
        stopped = client.post("/stop")
        assert stopped.status_code == 200
        assert stopped.json()["active_test_id"] is None
        assert stopped.json()["state"] == "ready"
        files = client.get("/files").json()["files"]
        assert files
        newest = files[0]["name"]
        assert client.get(f"/files/{newest}").status_code == 200
        assert client.get(f"/files/{newest}/xlsx").status_code == 200
