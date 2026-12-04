import time
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app


def test_health_and_simulator_flow() -> None:
    with TestClient(app) as client:
        assert client.get("/health").json()["ok"] is True
        initial = client.get("/status").json()
        assert initial["connected"] is False
        assert initial["stop_enabled"] is False
        assert initial["telemetry"]["measurements_valid"] is False
        connected = client.post("/connect")
        assert connected.status_code == 200
        connected_status = connected.json()
        assert connected_status["connected"] is True
        assert connected_status["stop_enabled"] is True
        assert connected_status["telemetry"]["stop_enabled"] is True
        assert connected_status["telemetry"]["measurements_valid"] is True
        throttle = client.post("/throttle", json={"value": 35})
        assert throttle.status_code == 200
        assert client.post("/stop").status_code == 200
        disconnected = client.post("/disconnect")
        assert disconnected.status_code == 200
        assert disconnected.json()["connected"] is False
        assert disconnected.json()["stop_enabled"] is False
        assert disconnected.json()["telemetry"]["measurements_valid"] is False
        assert disconnected.json()["telemetry"]["actual_throttle"] == 0.0
        assert disconnected.json()["telemetry"]["commanded_throttle"] == 0.0
        assert disconnected.json()["telemetry"]["armed"] is False
        assert disconnected.json()["telemetry"]["esc_output_active"] is False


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
        assert started.json()["active_test_mode"] == "manual"
        assert client.post("/throttle", json={"value": 25}).status_code == 200
        stopped = client.post("/stop")
        assert stopped.status_code == 200
        assert stopped.json()["active_test_id"] is None
        assert stopped.json()["active_test_mode"] is None
        assert stopped.json()["state"] == "ready"
        files = client.get("/files").json()["files"]
        assert files
        newest = files[0]["name"]
        assert client.get(f"/files/{newest}").status_code == 200
        xlsx = client.get(f"/files/{newest}/xlsx")
        assert xlsx.status_code == 200
        workbook = load_workbook(BytesIO(xlsx.content), data_only=True)
        assert workbook.sheetnames == ["Summary", "Telemetry"]


def test_linear_and_step_profiles_complete() -> None:
    with TestClient(app) as client:
        assert client.post("/connect").status_code == 200
        linear = client.post(
            "/test/start",
            json={"mode": "linear", "duration_seconds": 0.1, "target_throttle_percent": 20},
        )
        assert linear.status_code == 200
        assert linear.json()["active_test_mode"] == "linear"
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            status = client.get("/status").json()
            if status["active_test_id"] is None:
                break
            time.sleep(0.05)
        assert status["state"] == "completed"
        assert status["active_test_mode"] is None

        step = client.post(
            "/test/start",
            json={
                "mode": "step",
                "steps": [
                    {"throttle_percent": 10, "hold_seconds": 0.1},
                    {"throttle_percent": 20, "hold_seconds": 0.1},
                ],
            },
        )
        assert step.status_code == 200
        assert step.json()["active_test_mode"] == "step"
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            status = client.get("/status").json()
            if status["active_test_id"] is None:
                break
            time.sleep(0.05)
        assert status["state"] == "completed"


def test_reconnect_does_not_reset_active_manual_session() -> None:
    with TestClient(app) as client:
        assert client.post("/connect").status_code == 200
        started = client.post("/test/start", json={"mode": "manual"})
        assert started.status_code == 200
        test_id = started.json()["active_test_id"]

        reconnected = client.post("/connect")
        assert reconnected.status_code == 200
        assert reconnected.json()["active_test_id"] == test_id
        assert reconnected.json()["active_test_mode"] == "manual"
        assert reconnected.json()["state"] == "running"


def test_manual_throttle_is_locked_during_linear_profile() -> None:
    with TestClient(app) as client:
        assert client.post("/connect").status_code == 200
        started = client.post(
            "/test/start",
            json={
                "mode": "linear",
                "duration_seconds": 2,
                "target_throttle_percent": 30,
            },
        )
        assert started.status_code == 200
        blocked = client.post("/throttle", json={"value": 90})
        assert blocked.status_code == 409
        client.post("/test/abort")


def test_sensor_adjustments_are_blocked_during_active_test() -> None:
    with TestClient(app) as client:
        assert client.post("/connect").status_code == 200
        started = client.post("/test/start", json={"mode": "manual"})
        assert started.status_code == 200

        tare = client.post("/tare")
        calibration = client.post("/calibrate", json={"known_grams": 500})
        assert tare.status_code == 409
        assert calibration.status_code == 409

        stopped = client.post("/stop")
        assert stopped.status_code == 200


def test_serial_connect_requires_a_port() -> None:
    with TestClient(app) as client:
        response = client.post("/connect", json={"mode": "serial"})
        assert response.status_code == 422


def test_ports_endpoint_has_expected_shape() -> None:
    with TestClient(app) as client:
        response = client.get("/ports")
        assert response.status_code == 200
        payload = response.json()
        assert "available" in payload
        assert isinstance(payload["ports"], list)


def test_root_is_native_desktop_api_not_browser_frontend() -> None:
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/json")
        assert response.json()["client"] == "native-desktop"


def test_api_cors_allows_desktop_origin_but_not_arbitrary_web_origins() -> None:
    with TestClient(app) as client:
        allowed = client.options(
            "/status",
            headers={
                "Origin": "http://127.0.0.1:1420",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert allowed.status_code == 200
        assert allowed.headers["access-control-allow-origin"] == "http://127.0.0.1:1420"

        allowed_get = client.get(
            "/health",
            headers={"Origin": "http://127.0.0.1:1420"},
        )
        assert allowed_get.status_code == 200
        assert allowed_get.headers["access-control-allow-origin"] == "http://127.0.0.1:1420"

        rejected = client.options(
            "/status",
            headers={
                "Origin": "https://example.invalid",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert rejected.status_code == 400
        assert "access-control-allow-origin" not in rejected.headers

        rejected_request = client.get(
            "/health",
            headers={"Origin": "https://example.invalid"},
        )
        assert rejected_request.status_code == 403
