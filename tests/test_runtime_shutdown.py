import asyncio
from pathlib import Path

from app import models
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


class ProfileFailureDevice(StopAckFailureDevice):
    mode = "simulator"
    control_enabled = True

    async def set_throttle(self, value: float) -> None:
        raise RuntimeError("profile command failed")


def test_disconnect_closes_device_but_keeps_error_when_stop_ack_missing(tmp_path: Path) -> None:
    async def scenario() -> None:
        runtime = BenchRuntime(tmp_path)
        device = StopAckFailureDevice()
        runtime.device = device
        runtime.state = BenchState.READY
        runtime.latest = models.Telemetry(
            connected=True,
            actual_throttle=42.0,
            commanded_throttle=45.0,
            armed=True,
            esc_output_active=True,
            measurements_valid=True,
        )

        status = await runtime.disconnect()

        assert device.closed is True
        assert status["connected"] is False
        assert status["state"] == BenchState.ERROR.value
        assert "STOP ACK timeout" in status["last_error"]
        assert status["telemetry"]["actual_throttle"] == 42.0
        assert status["telemetry"]["commanded_throttle"] == 45.0
        assert status["telemetry"]["armed"] is True
        assert status["telemetry"]["esc_output_active"] is True
        assert status["telemetry"]["measurements_valid"] is False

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


def test_profile_error_and_missing_stop_ack_latch_runtime_error(tmp_path: Path) -> None:
    async def scenario() -> None:
        runtime = BenchRuntime(tmp_path)
        device = ProfileFailureDevice()
        runtime.device = device
        runtime.state = BenchState.READY

        await runtime.start_test(
            models.TestStartRequest(
                mode=models.TestMode.LINEAR,
                duration_seconds=0.1,
                target_throttle_percent=20,
            )
        )
        task = runtime.test_task
        assert task is not None
        await task

        status = runtime.status()
        assert status["state"] == BenchState.ERROR.value
        assert status["active_test_id"] is None
        assert status["active_test_mode"] is None
        assert "profile command failed" in status["last_error"]
        assert "STOP не подтверждён" in status["last_error"]
        assert runtime.logger.active is False

        await runtime.close()

    asyncio.run(scenario())



class ManualStartFailureDevice:
    mode = "simulator"
    control_enabled = True
    stop_enabled = True

    def __init__(self) -> None:
        self.connected = True
        self.state = BenchState.READY
        self.stopped = False
        self.closed = False

    async def set_throttle(self, value: float) -> None:
        raise RuntimeError("initial zero command failed")

    async def stop(self) -> None:
        self.stopped = True
        self.state = BenchState.READY

    async def close(self) -> None:
        self.connected = False
        self.closed = True


def test_manual_start_failure_rolls_back_session_and_latches_error(tmp_path: Path) -> None:
    async def scenario() -> None:
        runtime = BenchRuntime(tmp_path)
        device = ManualStartFailureDevice()
        runtime.device = device
        runtime.state = BenchState.READY

        try:
            await runtime.start_test(models.TestStartRequest(mode=models.TestMode.MANUAL))
        except RuntimeError as error:
            assert "initial zero command failed" in str(error)
        else:
            raise AssertionError("manual session should not start after a failed zero command")

        status = runtime.status()
        assert device.stopped is True
        assert status["state"] == BenchState.ERROR.value
        assert status["active_test_id"] is None
        assert status["active_test_mode"] is None
        assert runtime.logger.active is False

        await runtime.close()
        assert device.closed is True

    asyncio.run(scenario())
