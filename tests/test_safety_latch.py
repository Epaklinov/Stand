import pytest

from app.devices.simulator import SimulatedBench
from app.models import BenchState


@pytest.mark.asyncio
async def test_reconnect_does_not_clear_latched_emergency_stop() -> None:
    device = SimulatedBench()
    await device.connect()
    device.set_emergency_stop("latched test fault")

    # A repeated /connect operation must not clear the fault latch.
    await device.connect()
    telemetry = await device.read_telemetry()

    assert telemetry.emergency_stop is True
    assert telemetry.safety_message == "latched test fault"
    assert device.state == BenchState.ERROR
