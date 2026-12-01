import asyncio

import pytest

from app.devices.serial import (
    CAP_STOP,
    CAP_TELEMETRY,
    FLAG_ESTOP,
    FLAG_ESC_OUTPUT_ACTIVE,
    HELLO_ACK_STRUCT,
    MSG_HEARTBEAT,
    MSG_HELLO,
    MSG_STATUS,
    MSG_TELEMETRY,
    TELEMETRY_STRUCT,
    SerialBench,
    SerialBridge,
    decode_telemetry,
    serial_ports,
)
from app.models import BenchState, Telemetry
from app.protocol import STATUS_ACK_STRUCT, Packet, ProtocolError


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
    assert telemetry.measurements_valid is True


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
            self.heartbeat_count = 0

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
                ack_payload = STATUS_ACK_STRUCT.pack(packet.sequence, 0, 0, 0)
                await self._queue.put(
                    Packet(MSG_STATUS, (packet.sequence + 1) & 0xFFFF, ack_payload)
                )
            elif packet.message_type == MSG_HEARTBEAT:
                self.heartbeat_count += 1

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
        await asyncio.sleep(0.55)
        assert device.transport.heartbeat_count >= 1

        telemetry = await device.read_telemetry()
        assert telemetry.connected is True
        assert telemetry.device_mode == "serial"
        assert telemetry.control_enabled is False
        assert telemetry.stop_enabled is True

        await device.stop()
        assert device.last_command_ack is not None
        assert device.last_command_ack[1] == 0

        with pytest.raises(RuntimeError, match="заблокировано"):
            await device.set_throttle(25)

        await device.close()
        assert device.connected is False

        # A rebooted MCU may restart its packet sequence at the same value.
        await device.connect()
        assert device.connected is True
        assert device.firmware_version == (1, 2)
        await device.close()

    asyncio.run(scenario())



def test_sensor_fault_flag_is_reported_as_error() -> None:
    from app.devices.serial import FLAG_SENSOR_FAULT

    payload = TELEMETRY_STRUCT.pack(
        1, FLAG_SENSOR_FAULT, 0, 0, 0, 0, 24_000, 0, 2_500, 0
    )
    telemetry = decode_telemetry(Packet(MSG_TELEMETRY, 2, payload))

    assert telemetry.state.value == "error"
    assert telemetry.emergency_stop is False
    assert telemetry.measurements_valid is False
    assert "ошибке датчика" in (telemetry.safety_message or "")


def test_serial_rx_sequence_rejects_duplicate_and_old_frames() -> None:
    device = SerialBench("COM_TEST")

    assert device._accept_rx_sequence(65534) is True
    assert device._accept_rx_sequence(65535) is True
    assert device._accept_rx_sequence(0) is True  # uint16 wraparound
    assert device._accept_rx_sequence(0) is False  # duplicate
    assert device._accept_rx_sequence(65535) is False  # old/out of order
    assert device._accept_rx_sequence(2) is True  # packet gap is allowed


def test_serial_bridge_open_clears_previous_session_buffers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys
    from types import SimpleNamespace

    class FakeSerial:
        def __init__(self, *_args, **_kwargs) -> None:
            self.is_open = True

        def read(self, _size: int) -> bytes:
            return b""

        def write(self, data: bytes) -> int:
            return len(data)

        def flush(self) -> None:
            pass

        def close(self) -> None:
            self.is_open = False

    monkeypatch.setitem(sys.modules, "serial", SimpleNamespace(Serial=FakeSerial))

    async def scenario() -> None:
        bridge = SerialBridge("COM_FAKE")
        bridge._parser.feed(b"\xAA\x55\x01")
        bridge._packets.put_nowait(Packet(MSG_TELEMETRY, 99, b"stale"))
        await bridge.open()
        assert bridge.connected is True
        assert bridge._parser._buffer == bytearray()
        assert bridge._packets.empty()
        await bridge.close()
        assert bridge.connected is False

    asyncio.run(scenario())


def test_serial_rx_sequence_resets_when_mcu_uptime_restarts() -> None:
    device = SerialBench("COM_TEST")
    device._last_rx_sequence = 400
    device._last_uptime_ms = 25_000

    payload = TELEMETRY_STRUCT.pack(10, 0, 0, 0, 0, 0, 24_000, 0, 2_500, 0)
    rebooted_packet = Packet(MSG_TELEMETRY, 1, payload)
    assert device._accept_packet_sequence(rebooted_packet) is True
    assert device._last_rx_sequence == 1
    assert device._last_uptime_ms is None  # set after decoded telemetry

    device._last_uptime_ms = 10
    duplicate = Packet(MSG_TELEMETRY, 1, payload)
    assert device._accept_packet_sequence(duplicate) is False



def test_unconfigured_hardware_interlock_is_reported_as_error() -> None:
    from app.devices.serial import FLAG_HARDWARE_INTERLOCK_UNCONFIGURED

    payload = TELEMETRY_STRUCT.pack(
        10, FLAG_HARDWARE_INTERLOCK_UNCONFIGURED, 0, 0, 0, 0, 0, 0, 0, 0
    )
    telemetry = decode_telemetry(Packet(MSG_TELEMETRY, 8, payload))

    assert telemetry.state.value == "error"
    assert "Аппаратная блокировка не настроена" in (telemetry.safety_message or "")



def test_latched_software_safety_fault_is_reported_as_error() -> None:
    from app.devices.serial import FLAG_SAFETY_LATCHED

    payload = TELEMETRY_STRUCT.pack(10, FLAG_SAFETY_LATCHED, 0, 0, 0, 0, 0, 0, 0, 0)
    telemetry = decode_telemetry(Packet(MSG_TELEMETRY, 9, payload))

    assert telemetry.state.value == "error"
    assert "Защёлкнута программная аварийная защита" in (telemetry.safety_message or "")



def test_serial_heartbeat_failure_closes_uart_transport() -> None:
    class BrokenBridge:
        def __init__(self) -> None:
            self.connected = True
            self.last_error = None
            self.closed = False

        async def send(self, _packet: Packet) -> None:
            raise OSError("USB cable removed")

        async def close(self) -> None:
            self.connected = False
            self.closed = True

    async def scenario() -> None:
        device = SerialBench("COM_FAKE")
        bridge = BrokenBridge()
        device.transport = bridge  # type: ignore[assignment]
        device.connected = True
        await device._heartbeat_loop()
        assert device.connected is False
        assert device.state.value == "error"
        assert bridge.closed is True

    asyncio.run(scenario())


def test_serial_protocol_error_closes_uart_transport() -> None:
    class BrokenBridge:
        def __init__(self) -> None:
            self.connected = True
            self.last_error = None
            self.closed = False
            self.packet = Packet(0x30, 1, b"", version=99)

        async def receive(self, timeout: float) -> Packet:
            packet = self.packet
            self.packet = Packet(0x30, 2, b"", version=99)
            return packet

        async def close(self) -> None:
            self.connected = False
            self.closed = True

    async def scenario() -> None:
        device = SerialBench("COM_FAKE")
        bridge = BrokenBridge()
        device.transport = bridge  # type: ignore[assignment]
        device.connected = True
        await device._consume_packets()
        assert device.connected is False
        assert device.state.value == "error"
        assert bridge.closed is True

    asyncio.run(scenario())


def test_telemetry_armed_flag_is_exposed_to_pc_model() -> None:
    from app.devices.serial import FLAG_ARMED

    payload = TELEMETRY_STRUCT.pack(
        10, FLAG_ARMED, 0, 0, 0, 0, 24_000, 0, 2_500, 0
    )
    telemetry = decode_telemetry(Packet(MSG_TELEMETRY, 10, payload))

    assert telemetry.armed is True
    assert telemetry.state.value == "ready"


def test_stop_ack_with_estop_flag_keeps_serial_device_in_error() -> None:
    device = SerialBench("COM_TEST")
    device.connected = True
    device.state = BenchState.READY
    device.latest = Telemetry(connected=True, device_mode="serial")

    device._apply_status_ack((17, 0, FLAG_ESTOP, 0))

    assert device.state == BenchState.ERROR
    assert device.latest.state == BenchState.ERROR
    assert device.latest.safety_message == "Аппаратный E-Stop активен"


def test_stop_without_ack_is_not_reported_as_success() -> None:
    class NoAckTransport:
        async def send(self, _packet: Packet) -> None:
            return None

    async def scenario() -> None:
        device = SerialBench("COM_TEST")
        device.connected = True
        device.capabilities = CAP_STOP
        device.transport = NoAckTransport()

        with pytest.raises(RuntimeError, match="не подтвердил STOP"):
            await device.stop()

        assert device.state == BenchState.ERROR

    asyncio.run(scenario())


def test_throttle_lease_expiry_flag_is_reported_as_error() -> None:
    from app.devices.serial import FLAG_THROTTLE_LEASE_EXPIRED

    payload = TELEMETRY_STRUCT.pack(
        10, FLAG_THROTTLE_LEASE_EXPIRED, 0, 0, 0, 0, 24_000, 0, 2_500, 0
    )
    telemetry = decode_telemetry(Packet(MSG_TELEMETRY, 11, payload))

    assert telemetry.state == BenchState.ERROR
    assert "lease команды газа" in (telemetry.safety_message or "")


def test_telemetry_exposes_esc_output_active_flag() -> None:
    payload = TELEMETRY_STRUCT.pack(
        10, FLAG_ESC_OUTPUT_ACTIVE, 0, 0, 0, 0, 24_000, 0, 2_500, 0
    )
    telemetry = decode_telemetry(Packet(MSG_TELEMETRY, 12, payload))

    assert telemetry.esc_output_active is True


def test_stop_rejects_ack_while_esc_output_is_active() -> None:
    async def scenario() -> None:
        device = SerialBench("COM_TEST")
        device.connected = True
        device.capabilities = CAP_STOP

        async def send_with_active_output_ack(*_args, **_kwargs):
            return (17, 0, FLAG_ESC_OUTPUT_ACTIVE, 0)

        device._send_with_ack = send_with_active_output_ack

        with pytest.raises(RuntimeError, match="отключение ESC output"):
            await device.stop()

        assert device.state == BenchState.ERROR
        assert device.latest.esc_output_active is False

    asyncio.run(scenario())
