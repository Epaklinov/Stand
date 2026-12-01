import asyncio
from pathlib import Path

from app.models import BenchState
from app.services.runtime import BenchRuntime


class StopAckFailureDevice:
    mode = "serial"
    control_enabled = False
    stop_enabled = True

    def __init__(self) -> None:
        self.connected = True
        self.state = BenchState.READY
        self.closed = False

    async def stop(self) -> None:
        raise RuntimeError("controller STOP ACK timeout")

    async def close(self) -> None:
        self.connected = False
        self.closed = True


def test_disconnect_closes_device_but_keeps_error_when_stop_ack_missing(tmp_path: Path) -> None:
    async def scenario() -> None:
        runtime = BenchRuntime(tmp_path)
        device = StopAckFailureDevice()
        runtime.device = device
        runtime.state = BenchState.READY

        status = await runtime.disconnect()

        assert device.closed is True
        assert status["connected"] is False
        assert status["state"] == BenchState.ERROR.value
        assert "STOP ACK timeout" in status["last_error"]
        assert status["telemetry"]["actual_throttle"] == 0.0
        assert status["telemetry"]["armed"] is False

        await runtime.close()

    asyncio.run(scenario())


def test_stop_does_not_report_ready_when_controller_does_not_ack(tmp_path: Path) -> None:
    async def scenario() -> None:
        runtime = BenchRuntime(tmp_path)
        device = StopAckFailureDevice()
        runtime.device = device
        runtime.state = BenchState.READY

        status = await runtime.stop()

        assert device.connected is True
        assert status["state"] == BenchState.ERROR.value
        assert "STOP ACK timeout" in status["last_error"]

        await runtime.close()
        assert device.closed is True

    asyncio.run(scenario())
