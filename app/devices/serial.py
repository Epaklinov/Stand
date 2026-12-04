from __future__ import annotations

import asyncio
import struct
import time
from datetime import UTC, datetime
from typing import Any

from app.models import BenchState, Telemetry
from app.protocol import (
    PROTOCOL_VERSION,
    Packet,
    PacketParser,
    ProtocolError,
    decode_status_ack,
    encode_packet,
)

BAUDRATE = 230400
READ_TIMEOUT_S = 0.1
HANDSHAKE_TIMEOUT_S = 2.0
TELEMETRY_TIMEOUT_S = 1.5
HEARTBEAT_INTERVAL_S = 0.5

MSG_HELLO = 0x01
MSG_HELLO_ACK = 0x02
MSG_HEARTBEAT = 0x03
MSG_STOP = 0x11
MSG_TELEMETRY = 0x30
MSG_STATUS = 0x31
MSG_ERROR = 0x7F

COMMAND_RESULT_OK = 0
STOP_ACK_TIMEOUT_S = 1.0

CAP_TELEMETRY = 1 << 0
CAP_STOP = 1 << 1
FLAG_ESTOP = 1 << 0
FLAG_ESC_OUTPUT_ACTIVE = 1 << 1
FLAG_SENSOR_FAULT = 1 << 2
FLAG_LINK_TIMEOUT = 1 << 3
FLAG_HARDWARE_INTERLOCK_UNCONFIGURED = 1 << 4
FLAG_SAFETY_LATCHED = 1 << 5
FLAG_ARMED = 1 << 6
FLAG_THROTTLE_LEASE_EXPIRED = 1 << 7
ACK_FAULT_FLAGS = (
    FLAG_ESTOP
    | FLAG_SENSOR_FAULT
    | FLAG_LINK_TIMEOUT
    | FLAG_HARDWARE_INTERLOCK_UNCONFIGURED
    | FLAG_SAFETY_LATCHED
    | FLAG_THROTTLE_LEASE_EXPIRED
)

# Draft v1 payload, all little-endian:
# uptime_ms:u32, flags:u16, commanded_permille:u16, actual_permille:u16,
# thrust_mg:i32, rpm:u32, bus_mv:u32, current_ma:u32,
# temperature_centi_c:i16, hx711_raw:i32 = 32 bytes.
TELEMETRY_STRUCT = struct.Struct("<IHHHiIIIhi")
HELLO_ACK_STRUCT = struct.Struct("<BBH")  # fw_major:u8, fw_minor:u8, capabilities:u16


def list_serial_ports() -> dict[str, Any]:
    try:
        from serial.tools import list_ports
    except ImportError:
        return {
            "available": False,
            "ports": [],
            "install_hint": "Install pySerial with: python -m pip install pyserial",
        }

    ports = [
        {
            "device": item.device,
            "description": item.description or "Serial device",
            "hwid": item.hwid or "",
        }
        for item in list_ports.comports()
    ]
    return {"available": True, "ports": ports, "install_hint": None}


def decode_telemetry(packet: Packet) -> Telemetry:
    if packet.version != PROTOCOL_VERSION:
        raise ProtocolError(f"Неподдерживаемая версия протокола: {packet.version}")
    if packet.message_type != MSG_TELEMETRY:
        raise ProtocolError(f"Ожидался TELEMETRY, получен type=0x{packet.message_type:02X}")
    if len(packet.payload) != TELEMETRY_STRUCT.size:
        raise ProtocolError(
            f"Неверная длина TELEMETRY: {len(packet.payload)}, "
            f"ожидалось {TELEMETRY_STRUCT.size} байт"
        )

    (
        _uptime_ms,
        flags,
        commanded_permille,
        actual_permille,
        thrust_mg,
        rpm,
        bus_mv,
        current_ma,
        temperature_centi_c,
        hx711_raw,
    ) = TELEMETRY_STRUCT.unpack(packet.payload)

    thrust_g = max(0.0, thrust_mg / 1000.0)
    voltage_v = bus_mv / 1000.0
    current_a = current_ma / 1000.0
    power_w = voltage_v * current_a
    emergency_stop = bool(flags & FLAG_ESTOP)
    esc_output_active = bool(flags & FLAG_ESC_OUTPUT_ACTIVE)
    sensor_fault = bool(flags & FLAG_SENSOR_FAULT)
    link_timeout = bool(flags & FLAG_LINK_TIMEOUT)
    interlock_unconfigured = bool(flags & FLAG_HARDWARE_INTERLOCK_UNCONFIGURED)
    safety_latched = bool(flags & FLAG_SAFETY_LATCHED)
    armed = bool(flags & FLAG_ARMED)
    throttle_lease_expired = bool(flags & FLAG_THROTTLE_LEASE_EXPIRED)
    messages = []
    if emergency_stop:
        messages.append("Аппаратный E-Stop активен")
    if sensor_fault:
        messages.append("Контроллер сообщил об ошибке датчика")
    if link_timeout:
        messages.append("Истёк watchdog связи с ПК")
    if interlock_unconfigured:
        messages.append("Аппаратная блокировка не настроена")
    if safety_latched:
        messages.append("Защёлкнута программная аварийная защита")
    if throttle_lease_expired:
        messages.append("Истёк lease команды газа")

    return Telemetry(
        timestamp=datetime.now(UTC),
        connected=True,
        state=(
            BenchState.ERROR
            if (
                emergency_stop
                or sensor_fault
                or link_timeout
                or interlock_unconfigured
                or safety_latched
                or throttle_lease_expired
            )
            else BenchState.READY
        ),
        commanded_throttle=commanded_permille / 10.0,
        actual_throttle=actual_permille / 10.0,
        thrust_g=thrust_g,
        rpm=float(rpm),
        voltage_v=voltage_v,
        current_a=current_a,
        power_w=power_w,
        temperature_c=temperature_centi_c / 100.0,
        efficiency_g_w=thrust_g / power_w if power_w > 0 else 0.0,
        hx711_raw=hx711_raw,
        emergency_stop=emergency_stop,
        armed=armed,
        esc_output_active=esc_output_active,
        safety_message="; ".join(messages) or None,
        device_mode="serial",
        control_enabled=False,
        measurements_valid=not sensor_fault,
    )


class SerialBridge:
    """Async wrapper around pySerial with framed packet RX/TX."""

    def __init__(self, port: str, baudrate: int = BAUDRATE) -> None:
        self.port = port
        self.baudrate = baudrate
        self._serial = None
        self._parser = PacketParser()
        self._packets: asyncio.Queue[Packet] = asyncio.Queue(maxsize=128)
        self._reader_task: asyncio.Task[None] | None = None
        self._write_lock = asyncio.Lock()
        self.connected = False
        self.last_error: str | None = None

    async def open(self) -> None:
        if self.connected:
            return
        # A reopened port must not inherit buffered partial frames or stale packets.
        if self._serial is not None or self._reader_task is not None:
            await self.close()
        self._parser = PacketParser()
        self._packets = asyncio.Queue(maxsize=128)
        self.last_error = None
        try:
            import serial
        except ImportError as exc:
            raise RuntimeError(
                "pySerial не установлен. Выполните: python -m pip install pyserial"
            ) from exc

        try:
            self._serial = await asyncio.to_thread(
                serial.Serial,
                self.port,
                self.baudrate,
                timeout=READ_TIMEOUT_S,
                write_timeout=0.5,
            )
        except Exception as exc:  # noqa: BLE001 - OS/driver error surfaced to UI
            raise RuntimeError(f"Не удалось открыть {self.port}: {exc}") from exc

        self.connected = True
        self.last_error = None
        self._reader_task = asyncio.create_task(self._read_loop(), name="serial-rx")

    async def send(self, packet: Packet) -> None:
        if not self.connected or self._serial is None:
            raise RuntimeError("Serial-порт не открыт")
        frame = encode_packet(packet)
        async with self._write_lock:
            await asyncio.to_thread(self._serial.write, frame)
            await asyncio.to_thread(self._serial.flush)

    async def receive(self, timeout: float) -> Packet:
        return await asyncio.wait_for(self._packets.get(), timeout=timeout)

    async def close(self) -> None:
        self.connected = False
        serial_obj = self._serial
        self._serial = None
        if serial_obj is not None:
            try:
                await asyncio.to_thread(serial_obj.close)
            except Exception:  # noqa: BLE001 - best-effort OS handle cleanup
                pass
        task = self._reader_task
        self._reader_task = None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _read_loop(self) -> None:
        try:
            while self.connected and self._serial is not None:
                chunk = await asyncio.to_thread(self._serial.read, 256)
                if not chunk:
                    continue
                for packet in self._parser.feed(chunk):
                    if self._packets.full():
                        try:
                            self._packets.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    self._packets.put_nowait(packet)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            self.connected = False


class SerialBench:
    """Read-only ESP32 adapter until the payload contract and hardware are approved."""

    mode = "serial"
    control_enabled = False

    @property
    def stop_enabled(self) -> bool:
        return self.connected and bool(self.capabilities & CAP_STOP)

    def __init__(self, port: str, baudrate: int = BAUDRATE) -> None:
        self.port = port
        self.transport = SerialBridge(port, baudrate)
        self.connected = False
        self.state = BenchState.DISCONNECTED
        self.latest = Telemetry(device_mode="serial", control_enabled=False)
        self.firmware_version: tuple[int, int] | None = None
        self.capabilities = 0
        self._consumer_task: asyncio.Task[None] | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._hello: asyncio.Future[None] | None = None
        self._first_telemetry = asyncio.Event()
        self._last_telemetry_at = 0.0
        self._sequence = 0
        self._last_rx_sequence: int | None = None
        self._last_uptime_ms: int | None = None
        self._stale_packets = 0
        self._ack_waiters: dict[int, asyncio.Future[tuple[int, int, int, int]]] = {}
        self.last_command_ack: tuple[int, int, int, int] | None = None

    async def connect(self) -> None:
        if self.connected:
            return
        # The MCU may reboot and restart its uint16 sequence after USB reconnect.
        self._last_rx_sequence = None
        self._last_uptime_ms = None
        self._stale_packets = 0
        self.firmware_version = None
        self.capabilities = 0
        self._last_telemetry_at = 0.0
        self.last_command_ack = None
        self.latest = Telemetry(device_mode="serial", control_enabled=False)
        await self.transport.open()
        loop = asyncio.get_running_loop()
        self._hello = loop.create_future()
        self._first_telemetry.clear()
        self._consumer_task = asyncio.create_task(
            self._consume_packets(), name="serial-device-consumer"
        )
        try:
            await self._send(MSG_HELLO)
            await asyncio.wait_for(self._hello, timeout=HANDSHAKE_TIMEOUT_S)
            await asyncio.wait_for(self._first_telemetry.wait(), timeout=HANDSHAKE_TIMEOUT_S)
            self.connected = True
            self.state = self.latest.state
            self.latest.connected = True
            if self.capabilities & CAP_STOP:
                ack = await self._send_with_ack(
                    MSG_STOP,
                    timeout=STOP_ACK_TIMEOUT_S,
                )
                if ack[1] != COMMAND_RESULT_OK:
                    raise RuntimeError(
                        f"Контроллер отклонил STOP: result_code={ack[1]}"
                    )
                if ack[2] & (FLAG_ARMED | FLAG_ESC_OUTPUT_ACTIVE) or ack[3] != 0:
                    raise RuntimeError(
                        "Контроллер не подтвердил DISARM/нулевой уставки "
                        "и отключение ESC output"
                    )
            self._heartbeat_task = asyncio.create_task(
                self._heartbeat_loop(), name="serial-host-heartbeat"
            )
        except Exception:
            await self.close()
            raise

    async def close(self) -> None:
        self.connected = False
        self.state = BenchState.DISCONNECTED
        for waiter in self._ack_waiters.values():
            if not waiter.done():
                waiter.cancel()
        self._ack_waiters.clear()
        heartbeat_task = self._heartbeat_task
        self._heartbeat_task = None
        if heartbeat_task is not None and heartbeat_task is not asyncio.current_task():
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
        await self.transport.close()
        task = self._consumer_task
        self._consumer_task = None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def set_throttle(self, value: float) -> None:
        raise RuntimeError(
            "Управление приводом через Serial заблокировано: "
            "сначала требуется согласовать payload и провести аппаратные испытания"
        )

    async def stop(self) -> None:
        if not self.connected:
            return
        if not self.capabilities & CAP_STOP:
            raise RuntimeError("Контроллер не объявил capability STOP")
        try:
            ack = await self._send_with_ack(MSG_STOP, timeout=STOP_ACK_TIMEOUT_S)
        except TimeoutError as exc:
            self.state = BenchState.ERROR
            raise RuntimeError("Контроллер не подтвердил STOP в установленный срок") from exc
        if ack[1] != COMMAND_RESULT_OK:
            self.state = BenchState.ERROR
            raise RuntimeError(f"Контроллер отклонил STOP: result_code={ack[1]}")
        if ack[2] & (FLAG_ARMED | FLAG_ESC_OUTPUT_ACTIVE) or ack[3] != 0:
            self.state = BenchState.ERROR
            raise RuntimeError(
                "Контроллер не подтвердил DISARM/нулевую уставку "
                "и отключение ESC output"
            )
        if self.state != BenchState.ERROR:
            self.state = BenchState.READY

    async def tare(self) -> None:
        raise RuntimeError("Тарирование реального датчика пока не реализовано")

    async def calibrate(self, known_grams: float) -> None:
        raise RuntimeError("Калибровка реального датчика пока не реализована")

    async def read_telemetry(self) -> Telemetry:
        if not self.connected:
            raise RuntimeError("Serial-контроллер не подключён")
        age = time.monotonic() - self._last_telemetry_at
        if age > TELEMETRY_TIMEOUT_S:
            await self.close()
            self.state = BenchState.ERROR
            raise RuntimeError(f"Потеря телеметрии от {self.port}: {age:.1f} с")
        return self.latest.model_copy(deep=True, update={"stop_enabled": self.stop_enabled})

    def _apply_status_ack(self, ack: tuple[int, int, int, int]) -> None:
        _, result_code, status_flags, accepted_permille = ack
        messages: list[str] = []
        if status_flags & FLAG_ESTOP:
            messages.append("Аппаратный E-Stop активен")
        if status_flags & FLAG_SENSOR_FAULT:
            messages.append("Контроллер сообщил об ошибке датчика")
        if status_flags & FLAG_LINK_TIMEOUT:
            messages.append("Истёк watchdog связи с ПК")
        if status_flags & FLAG_HARDWARE_INTERLOCK_UNCONFIGURED:
            messages.append("Аппаратная блокировка не настроена")
        if status_flags & FLAG_SAFETY_LATCHED:
            messages.append("Защёлкнута программная аварийная защита")
        if status_flags & FLAG_THROTTLE_LEASE_EXPIRED:
            messages.append("Истёк lease команды газа")
        if result_code != COMMAND_RESULT_OK:
            messages.append(f"Команда отклонена: result_code={result_code}")

        updates: dict[str, Any] = {
            "commanded_throttle": accepted_permille / 10.0,
            "armed": bool(status_flags & FLAG_ARMED),
            "esc_output_active": bool(status_flags & FLAG_ESC_OUTPUT_ACTIVE),
        }
        if status_flags & ACK_FAULT_FLAGS or result_code != COMMAND_RESULT_OK:
            self.state = BenchState.ERROR
            updates["state"] = BenchState.ERROR
            updates["safety_message"] = "; ".join(messages) or "Команда контроллера отклонена"
        self.latest = self.latest.model_copy(update=updates)

    def _accept_rx_sequence(self, sequence: int) -> bool:
        """Accept forward uint16 sequence movement, including wraparound.

        Duplicate and old packets are ignored. A gap is allowed because UART
        telemetry may be dropped by the bounded receive queue.
        """
        if self._last_rx_sequence is None:
            self._last_rx_sequence = sequence
            return True
        delta = (sequence - self._last_rx_sequence) & 0xFFFF
        if delta == 0 or delta >= 0x8000:
            return False
        self._last_rx_sequence = sequence
        return True

    def _accept_packet_sequence(self, packet: Packet) -> bool:
        # HELLO_ACK starts a fresh device session. Its sequence may restart too.
        if packet.message_type == MSG_HELLO_ACK and self._hello and not self._hello.done():
            self._last_rx_sequence = None
            self._last_uptime_ms = None

        # A lower MCU uptime indicates reboot (or uint32 uptime wrap), so restart
        # the RX sequence window before validating this telemetry packet.
        if packet.message_type == MSG_TELEMETRY and len(packet.payload) == TELEMETRY_STRUCT.size:
            uptime_ms = TELEMETRY_STRUCT.unpack_from(packet.payload)[0]
            if self._last_uptime_ms is not None and uptime_ms < self._last_uptime_ms:
                self._last_rx_sequence = None
                self._last_uptime_ms = None

        return self._accept_rx_sequence(packet.sequence)

    async def _heartbeat_loop(self) -> None:
        try:
            while self.connected and self.transport.connected:
                await self._send(MSG_HEARTBEAT)
                await asyncio.sleep(HEARTBEAT_INTERVAL_S)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - surfaced through status/telemetry
            self.transport.last_error = str(exc)
            self.connected = False
            self.state = BenchState.ERROR
            await self.transport.close()

    async def _send(self, message_type: int, payload: bytes = b"") -> int:
        self._sequence = (self._sequence + 1) & 0xFFFF
        sequence = self._sequence
        await self.transport.send(Packet(message_type, sequence, payload))
        return sequence

    async def _send_with_ack(
        self,
        message_type: int,
        payload: bytes = b"",
        timeout: float = STOP_ACK_TIMEOUT_S,
    ) -> tuple[int, int, int, int]:
        self._sequence = (self._sequence + 1) & 0xFFFF
        sequence = self._sequence
        future = asyncio.get_running_loop().create_future()
        self._ack_waiters[sequence] = future
        try:
            await self.transport.send(Packet(message_type, sequence, payload))
            return await asyncio.wait_for(future, timeout=timeout)
        finally:
            self._ack_waiters.pop(sequence, None)

    async def _consume_packets(self) -> None:
        try:
            while self.transport.connected:
                try:
                    packet = await self.transport.receive(timeout=0.25)
                except TimeoutError:
                    if self.transport.last_error:
                        raise RuntimeError(self.transport.last_error)
                    continue

                if packet.version != PROTOCOL_VERSION:
                    raise ProtocolError(
                        f"Версия протокола устройства {packet.version}, "
                        f"ожидалась {PROTOCOL_VERSION}"
                    )
                if not self._accept_packet_sequence(packet):
                    self._stale_packets += 1
                    continue
                if packet.message_type == MSG_HELLO_ACK:
                    if len(packet.payload) != HELLO_ACK_STRUCT.size:
                        raise ProtocolError("Неверный размер HELLO_ACK")
                    major, minor, capabilities = HELLO_ACK_STRUCT.unpack(packet.payload)
                    self.firmware_version = (major, minor)
                    self.capabilities = capabilities
                    if not (capabilities & CAP_TELEMETRY):
                        raise ProtocolError("Устройство не объявило capability TELEMETRY")
                    if self._hello and not self._hello.done():
                        self._hello.set_result(None)
                elif packet.message_type == MSG_TELEMETRY:
                    self.latest = decode_telemetry(packet)
                    self._last_uptime_ms = TELEMETRY_STRUCT.unpack_from(packet.payload)[0]
                    self._last_telemetry_at = time.monotonic()
                    self._first_telemetry.set()
                elif packet.message_type == MSG_STATUS:
                    ack = decode_status_ack(packet.payload)
                    self.last_command_ack = ack
                    self._apply_status_ack(ack)
                    waiter = self._ack_waiters.get(ack[0])
                    if waiter is not None and not waiter.done():
                        waiter.set_result(ack)
                elif packet.message_type == MSG_ERROR:
                    detail = packet.payload.decode("utf-8", errors="replace")[:200]
                    raise RuntimeError(f"ESP32 сообщил об ошибке: {detail or 'unknown'}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            if self._hello and not self._hello.done():
                self._hello.set_exception(exc)
            self.transport.last_error = str(exc)
            self.connected = False
            self.state = BenchState.ERROR
            for waiter in self._ack_waiters.values():
                if not waiter.done():
                    waiter.set_exception(exc)
            await self.transport.close()


def serial_ports() -> dict[str, Any]:
    return list_serial_ports()
