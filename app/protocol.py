"""USB-UART binary framing, independent of the current simulator."""

from __future__ import annotations

from dataclasses import dataclass

MAGIC = b"\xAA\x55"
PROTOCOL_VERSION = 1
HEADER_AFTER_MAGIC_SIZE = 6
MAX_PAYLOAD_SIZE = 1024


class ProtocolError(ValueError):
    """Raised when a frame is invalid."""


def crc8_atm(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


@dataclass(frozen=True, slots=True)
class Packet:
    message_type: int
    sequence: int
    payload: bytes = b""
    version: int = PROTOCOL_VERSION


def encode_packet(packet: Packet) -> bytes:
    if not 0 <= packet.message_type <= 0xFF:
        raise ProtocolError("message_type вне диапазона uint8")
    if not 0 <= packet.sequence <= 0xFFFF:
        raise ProtocolError("sequence вне диапазона uint16")
    if len(packet.payload) > MAX_PAYLOAD_SIZE:
        raise ProtocolError("payload превышает максимальный размер")
    body = bytes((packet.version, packet.message_type))
    body += packet.sequence.to_bytes(2, "little")
    body += len(packet.payload).to_bytes(2, "little")
    body += packet.payload
    return MAGIC + body + bytes((crc8_atm(body),))


class PacketParser:
    """Incremental parser tolerant to noise, split reads and concatenated frames."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[Packet]:
        self._buffer.extend(data)
        packets: list[Packet] = []
        while True:
            marker = self._buffer.find(MAGIC)
            if marker < 0:
                keep = 1 if self._buffer[-1:] == MAGIC[:1] else 0
                self._buffer[:] = self._buffer[-1:] if keep else b""
                break
            if marker:
                del self._buffer[:marker]
            if len(self._buffer) < 2 + HEADER_AFTER_MAGIC_SIZE:
                break
            version = self._buffer[2]
            message_type = self._buffer[3]
            sequence = int.from_bytes(self._buffer[4:6], "little")
            length = int.from_bytes(self._buffer[6:8], "little")
            if length > MAX_PAYLOAD_SIZE:
                del self._buffer[0]
                continue
            frame_size = 2 + HEADER_AFTER_MAGIC_SIZE + length + 1
            if len(self._buffer) < frame_size:
                break
            body = bytes(self._buffer[2 : frame_size - 1])
            received_crc = self._buffer[frame_size - 1]
            if crc8_atm(body) != received_crc:
                del self._buffer[0]
                continue
            payload = bytes(self._buffer[8 : 8 + length])
            packets.append(Packet(message_type, sequence, payload, version))
            del self._buffer[:frame_size]
        return packets
