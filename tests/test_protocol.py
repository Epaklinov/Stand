import pytest

from app.protocol import (
    STATUS_ACK_STRUCT,
    THROTTLE_COMMAND_STRUCT,
    Packet,
    PacketParser,
    ProtocolError,
    crc8_atm,
    decode_status_ack,
    encode_packet,
    encode_throttle_command,
)


def test_crc8_atm_check_value() -> None:
    assert crc8_atm(b"123456789") == 0xF4


def test_packet_round_trip() -> None:
    packet = Packet(message_type=0x30, sequence=513, payload=b"telemetry")
    assert PacketParser().feed(encode_packet(packet)) == [packet]


def test_incremental_and_concatenated_frames() -> None:
    first = encode_packet(Packet(message_type=1, sequence=1, payload=b"a"))
    second = encode_packet(Packet(message_type=2, sequence=2, payload=b"bc"))
    parser = PacketParser()
    assert parser.feed(b"noise" + first[:4]) == []
    assert parser.feed(first[4:] + second) == [
        Packet(message_type=1, sequence=1, payload=b"a"),
        Packet(message_type=2, sequence=2, payload=b"bc"),
    ]


def test_corrupt_frame_is_discarded_and_next_frame_recovers() -> None:
    bad = bytearray(encode_packet(Packet(message_type=1, sequence=1, payload=b"bad")))
    bad[-1] ^= 0xFF
    good = encode_packet(Packet(message_type=2, sequence=2, payload=b"ok"))
    assert PacketParser().feed(bytes(bad) + good) == [
        Packet(message_type=2, sequence=2, payload=b"ok")
    ]



def test_throttle_command_codec_has_fixed_little_endian_layout() -> None:
    payload = encode_throttle_command(command_id=0x1234, throttle_permille=750)
    assert payload == b"\x34\x12\xee\x02\xfa\x00"
    assert THROTTLE_COMMAND_STRUCT.unpack(payload) == (0x1234, 750, 250)


@pytest.mark.parametrize(
    ("command_id", "throttle", "lease"),
    [
        (-1, 0, 250),
        (0x10000, 0, 250),
        (1, -1, 250),
        (1, 1001, 250),
        (1, 500, 49),
        (1, 500, 251),
    ],
)
def test_throttle_command_rejects_out_of_range_values(
    command_id: int, throttle: int, lease: int
) -> None:
    with pytest.raises(ProtocolError):
        encode_throttle_command(command_id, throttle, lease)


def test_status_ack_codec_round_trip_and_length_validation() -> None:
    payload = STATUS_ACK_STRUCT.pack(0x1234, 0, 0x03, 750)
    assert decode_status_ack(payload) == (0x1234, 0, 0x03, 750)
    with pytest.raises(ProtocolError, match="Неверная длина"):
        decode_status_ack(b"short")
    with pytest.raises(ProtocolError, match="accepted_permille"):
        decode_status_ack(STATUS_ACK_STRUCT.pack(1, 0, 0, 1001))


from app.protocol import ARM_STRUCT, encode_arm_request


def test_arm_nonce_codec_matches_little_endian_wire_format() -> None:
    payload = encode_arm_request(0x12345678)
    assert payload == b"\x78\x56\x34\x12"
    assert ARM_STRUCT.unpack(payload) == (0x12345678,)


@pytest.mark.parametrize("nonce", [0, -1, 0x1_0000_0000])
def test_arm_nonce_rejects_invalid_values(nonce: int) -> None:
    with pytest.raises(ProtocolError, match="ARM nonce"):
        encode_arm_request(nonce)
