import pytest

from app.protocol import Packet, ProtocolError, StreamDecoder, decode_packet, encode_packet


def test_packet_round_trip() -> None:
    original = Packet(message_type=0x20, sequence=65530, payload=b"telemetry")
    assert decode_packet(encode_packet(original)) == original


def test_stream_decoder_handles_fragmented_and_concatenated_frames() -> None:
    first = encode_packet(Packet(message_type=1, sequence=1, payload=b"a"))
    second = encode_packet(Packet(message_type=2, sequence=2, payload=b"bc"))
    decoder = StreamDecoder()

    assert decoder.feed(first[:4]) == []
    assert decoder.feed(first[4:] + second) == [
        Packet(message_type=1, sequence=1, payload=b"a"),
        Packet(message_type=2, sequence=2, payload=b"bc"),
    ]


def test_crc_mismatch_is_rejected() -> None:
    frame = bytearray(encode_packet(Packet(message_type=1, sequence=1, payload=b"x")))
    frame[-1] ^= 0xFF
    with pytest.raises(ProtocolError, match="CRC"):
        decode_packet(bytes(frame))


def test_payload_limit_is_enforced() -> None:
    with pytest.raises(ProtocolError, match="exceeds"):
        encode_packet(Packet(message_type=1, sequence=1, payload=b"x" * 513))
