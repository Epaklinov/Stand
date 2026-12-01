from fastapi.testclient import TestClient

from app.main import create_app


def test_health_and_initial_state(tmp_path) -> None:
    with TestClient(create_app(tmp_path)) as client:
        assert client.get("/health").json()["ok"] is True
        status = client.get("/status").json()
        assert status["connected"] is False
        assert status["simulated"] is True


def test_simulator_connect_throttle_and_stop(tmp_path) -> None:
    with TestClient(create_app(tmp_path)) as client:
        connected = client.post("/connect", json={"mode": "simulator"})
        assert connected.status_code == 200
        assert connected.json()["connected"] is True

        applied = client.post("/throttle", json={"percent": 35})
        assert applied.status_code == 200
        assert applied.json()["commanded_throttle"] == 35

        stopped = client.post("/stop")
        assert stopped.status_code == 200
        assert stopped.json()["commanded_throttle"] == 0


def test_throttle_validation_and_emergency_latch(tmp_path) -> None:
    with TestClient(create_app(tmp_path)) as client:
        client.post("/connect", json={"mode": "simulator"})
        assert client.post("/throttle", json={"percent": 101}).status_code == 422

        assert client.post("/emergency-stop").status_code == 200
        assert client.post("/throttle", json={"percent": 10}).status_code == 409
        assert client.post("/reset-emergency-stop").status_code == 200
        assert client.post("/throttle", json={"percent": 10}).status_code == 200


def test_test_start_creates_csv_log(tmp_path) -> None:
    with TestClient(create_app(tmp_path)) as client:
        client.post("/connect", json={"mode": "simulator"})
        response = client.post("/test/start", json={
            "mode": "linear", "target_percent": 20, "duration_s": 0.2
        })
        assert response.status_code == 200
        assert response.json()["session"]["filename"].endswith(".csv")
        assert client.post("/test/abort").status_code == 200
        files = client.get("/files").json()["files"]
        assert len(files) == 1
