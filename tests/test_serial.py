import asyncio

import pytest

from app.devices.serial import (
    CAP_STOP,
    CAP_TELEMETRY,
    FLAG_ESTOP,
    HELLO_ACK_STRUCT,
    MSG_HELLO,
    MSG_TELEMETRY,
    TELEMETRY_STRUCT,
    SerialBench,
    decode_telemetry,
    serial_ports,
)
from app.protocol import Packet, ProtocolError


def test_telemetry_payload_decodes_fixed_units() -> None:
    payload = TELEMETRY_STRUCT.pack(
        12_345, 0, 500, 450, 125_500, 12_000, 24_000, 3_000, 3_750, -12_345
    )
    telemetry = decode_telemetry(Packet(MSG_TELEMETRY, 7, payload))

    assert telemetry.thrust_g == pytest.approx(125.5)
    assert telemetry.commanded_throttle == pytest.approx(50.0)
    assert telemetry.actual_throttle == pytest.approx(45.0)
    assert telemetry.rpm == 12_000
    assert telemetry.voltage_v == pytest.approx(24.0)
    assert telemetry.current_a == pytest.approx(3.0)
    assert telemetry.power_w == pytest.approx(72.0)
    assert telemetry.temperature_c == pytest.approx(37.5)
    assert telemetry.efficiency_g_w == pytest.approx(125.5 / 72.0)
    assert telemetry.hx711_raw == -12_345
    assert telemetry.device_mode == "serial"
    assert telemetry.control_enabled is False


def test_telemetry_estop_flag_is_reported_as_error() -> None:
    payload = TELEMETRY_STRUCT.pack(1, FLAG_ESTOP, 0, 0, 0, 0, 24_000, 0, 2_500, 0)
    telemetry = decode_telemetry(Packet(MSG_TELEMETRY, 1, payload))

    assert telemetry.emergency_stop is True
    assert telemetry.state.value == "error"
    assert "E-Stop" in (telemetry.safety_message or "")


def test_telemetry_decoder_rejects_wrong_payload_length() -> None:
    with pytest.raises(ProtocolError, match="Неверная длина"):
        decode_telemetry(Packet(MSG_TELEMETRY, 1, b"short"))


def test_serial_device_never_allows_throttle_or_calibration() -> None:
    device = SerialBench("COM_TEST")

    with pytest.raises(RuntimeError, match="заблокировано"):
        asyncio.run(device.set_throttle(10))
    with pytest.raises(RuntimeError, match="не реализовано"):
        asyncio.run(device.tare())
    with pytest.raises(RuntimeError, match="не реализована"):
        asyncio.run(device.calibrate(500))


def test_serial_ports_api_contract_is_stable() -> None:
    result = serial_ports()
    assert "available" in result
    assert isinstance(result["ports"], list)
    if result["available"]:
        assert all(
            {"device", "description", "hwid"} <= set(port) for port in result["ports"]
        )


def test_serial_bench_handshake_and_read_only_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.devices.serial as serial_module

    class FakeBridge:
        def __init__(self, _port: str, _baudrate: int = 230400) -> None:
            self.connected = False
            self.last_error = None
            self._queue: asyncio.Queue[Packet] = asyncio.Queue()
            self.stop_sent = False

        async def open(self) -> None:
            self.connected = True

        async def send(self, packet: Packet) -> None:
            if packet.message_type == MSG_HELLO:
                await self._queue.put(
                    Packet(
                        0x02,
                        packet.sequence,
                        HELLO_ACK_STRUCT.pack(1, 2, CAP_STOP | CAP_TELEMETRY),
                    )
                )
                telemetry_payload = TELEMETRY_STRUCT.pack(
                    10, 0, 0, 0, 0, 0, 24_000, 0, 2_500, 0
                )
                await self._queue.put(
                    Packet(MSG_TELEMETRY, packet.sequence + 1, telemetry_payload)
                )
            elif packet.message_type == 0x11:
                self.stop_sent = True

        async def receive(self, timeout: float) -> Packet:
            return await asyncio.wait_for(self._queue.get(), timeout=timeout)

        async def close(self) -> None:
            self.connected = False

    monkeypatch.setattr(serial_module, "SerialBridge", FakeBridge)

    async def scenario() -> None:
        device = SerialBench("COM_FAKE")
        await device.connect()
        assert device.connected is True
        assert device.firmware_version == (1, 2)
        assert device.control_enabled is False
        assert device.latest.voltage_v == pytest.approx(24.0)
        assert device.transport.stop_sent is True
        assert device.stop_enabled is True

        telemetry = await device.read_telemetry()
        assert telemetry.connected is True
        assert telemetry.device_mode == "serial"
        assert telemetry.control_enabled is False
        assert telemetry.stop_enabled is True

        with pytest.raises(RuntimeError, match="заблокировано"):
            await device.set_throttle(25)

        await device.close()
        assert device.connected is False

    asyncio.run(scenario())



def test_sensor_fault_flag_is_reported_as_error() -> None:
    from app.devices.serial import FLAG_SENSOR_FAULT

    payload = TELEMETRY_STRUCT.pack(
        1, FLAG_SENSOR_FAULT, 0, 0, 0, 0, 24_000, 0, 2_500, 0
    )
    telemetry = decode_telemetry(Packet(MSG_TELEMETRY, 2, payload))

    assert telemetry.state.value == "error"
    assert telemetry.emergency_stop is False
    assert "ошибке датчика" in (telemetry.safety_message or "")
