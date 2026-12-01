from app.protocol import Packet, PacketParser, crc8_atm, encode_packet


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
