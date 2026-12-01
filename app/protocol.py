from __future__ import annotations

from dataclasses import dataclass

SYNC = b"\xAA\x55"
PROTOCOL_VERSION = 1
MAX_PAYLOAD = 512
HEADER_SIZE = 8
CRC_SIZE = 1


class ProtocolError(ValueError):
    """Raised when a serial frame is malformed or fails CRC validation."""


@dataclass(frozen=True)
class Packet:
    message_type: int
    sequence: int
    payload: bytes = b""
    version: int = PROTOCOL_VERSION


def crc8(data: bytes, polynomial: int = 0x07, initial: int = 0x00) -> int:
    """CRC-8: poly 0x07, init 0x00, no reflection, xor-out 0x00."""
    crc = initial
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ polynomial) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def encode_packet(packet: Packet) -> bytes:
    if not 0 <= packet.message_type <= 0xFF:
        raise ProtocolError("message_type must fit in one byte")
    if not 0 <= packet.sequence <= 0xFFFF:
        raise ProtocolError("sequence must fit in uint16")
    if len(packet.payload) > MAX_PAYLOAD:
        raise ProtocolError(f"payload exceeds {MAX_PAYLOAD} bytes")
    body = (
        bytes((packet.version & 0xFF, packet.message_type))
        + packet.sequence.to_bytes(2, "little")
        + len(packet.payload).to_bytes(2, "little")
        + packet.payload
    )
    return SYNC + body + bytes((crc8(body),))


def decode_packet(frame: bytes) -> Packet:
    if len(frame) < HEADER_SIZE + CRC_SIZE:
        raise ProtocolError("frame is too short")
    if not frame.startswith(SYNC):
        raise ProtocolError("invalid sync marker")
    version = frame[2]
    message_type = frame[3]
    sequence = int.from_bytes(frame[4:6], "little")
    payload_length = int.from_bytes(frame[6:8], "little")
    if payload_length > MAX_PAYLOAD:
        raise ProtocolError("payload length exceeds protocol limit")
    expected = HEADER_SIZE + payload_length + CRC_SIZE
    if len(frame) != expected:
        raise ProtocolError(f"frame length mismatch: expected {expected}, got {len(frame)}")
    if crc8(frame[2:-1]) != frame[-1]:
        raise ProtocolError("CRC mismatch")
    if version != PROTOCOL_VERSION:
        raise ProtocolError(f"unsupported protocol version: {version}")
    return Packet(message_type, sequence, frame[8:-1], version)


class StreamDecoder:
    """Incremental decoder for UART reads that may split or combine packets."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, chunk: bytes) -> list[Packet]:
        self._buffer.extend(chunk)
        packets: list[Packet] = []
        while True:
            marker = self._buffer.find(SYNC)
            if marker < 0:
                keep = 1 if self._buffer.endswith(SYNC[:1]) else 0
                self._buffer[:] = self._buffer[-keep:] if keep else b""
                break
            if marker:
                del self._buffer[:marker]
            if len(self._buffer) < HEADER_SIZE:
                break
            payload_length = int.from_bytes(self._buffer[6:8], "little")
            if payload_length > MAX_PAYLOAD:
                del self._buffer[0]
                continue
            frame_length = HEADER_SIZE + payload_length + CRC_SIZE
            if len(self._buffer) < frame_length:
                break
            frame = bytes(self._buffer[:frame_length])
            try:
                packet = decode_packet(frame)
            except ProtocolError:
                del self._buffer[0]
                continue
            packets.append(packet)
            del self._buffer[:frame_length]
        return packets
