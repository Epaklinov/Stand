#include "mtb_protocol.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

typedef struct {
    size_t count;
    mtb_packet_t last;
} capture_t;

static void capture_packet(const mtb_packet_t *packet, void *context) {
    capture_t *capture = (capture_t *)context;
    capture->last = *packet;
    capture->count += 1u;
}

static void test_crc8_atm_check_value(void) {
    static const uint8_t check[] = "123456789";
    assert(mtb_crc8_atm(check, sizeof(check) - 1u) == 0xF4u);
}

static void test_encode_and_decode_round_trip(void) {
    mtb_packet_t input = {0};
    mtb_parser_t parser;
    capture_t capture = {0};
    uint8_t frame[MTB_MAX_FRAME_SIZE];
    const uint8_t payload[] = {0x00u, 0x7Fu, 0xAAu, 0x55u};
    size_t written = 0u;

    input.version = MTB_PROTOCOL_VERSION;
    input.message_type = 0x30u;
    input.sequence = 0x1234u;
    input.length = (uint16_t)sizeof(payload);
    memcpy(input.payload, payload, sizeof(payload));

    assert(mtb_encode_packet(&input, frame, sizeof(frame), &written));
    assert(written == MTB_FRAME_OVERHEAD + sizeof(payload));
    assert(frame[0] == MTB_MAGIC_0 && frame[1] == MTB_MAGIC_1);
    assert(frame[4] == 0x34u && frame[5] == 0x12u);

    mtb_parser_init(&parser);
    assert(mtb_parser_feed(&parser, frame, written, capture_packet, &capture) == 1u);
    assert(capture.count == 1u);
    assert(capture.last.version == input.version);
    assert(capture.last.message_type == input.message_type);
    assert(capture.last.sequence == input.sequence);
    assert(capture.last.length == input.length);
    assert(memcmp(capture.last.payload, payload, sizeof(payload)) == 0);
}

static void test_fragmented_frames_and_noise(void) {
    mtb_packet_t input = {0};
    mtb_parser_t parser;
    capture_t capture = {0};
    uint8_t frame[MTB_MAX_FRAME_SIZE];
    size_t written = 0u;

    input.version = MTB_PROTOCOL_VERSION;
    input.message_type = 0x02u;
    input.sequence = 7u;
    assert(mtb_encode_packet(&input, frame, sizeof(frame), &written));

    mtb_parser_init(&parser);
    assert(mtb_parser_feed(&parser, (const uint8_t *)"noise", 5u, capture_packet, &capture) == 0u);
    assert(mtb_parser_feed(&parser, frame, 4u, capture_packet, &capture) == 0u);
    assert(mtb_parser_feed(&parser, frame + 4u, written - 4u, capture_packet, &capture) == 1u);
    assert(capture.count == 1u);
    assert(capture.last.sequence == 7u);
}

static void test_bad_crc_resynchronizes_to_next_packet(void) {
    mtb_packet_t input = {0};
    mtb_parser_t parser;
    capture_t capture = {0};
    uint8_t bad[MTB_MAX_FRAME_SIZE];
    uint8_t good[MTB_MAX_FRAME_SIZE];
    uint8_t combined[2u * MTB_MAX_FRAME_SIZE];
    size_t bad_size = 0u;
    size_t good_size = 0u;

    input.version = MTB_PROTOCOL_VERSION;
    input.message_type = 0x30u;
    input.sequence = 11u;
    input.length = 1u;
    input.payload[0] = 0x42u;
    assert(mtb_encode_packet(&input, bad, sizeof(bad), &bad_size));
    bad[bad_size - 1u] ^= 0xFFu;

    input.message_type = 0x02u;
    input.sequence = 12u;
    input.length = 0u;
    assert(mtb_encode_packet(&input, good, sizeof(good), &good_size));

    memcpy(combined, bad, bad_size);
    memcpy(combined + bad_size, good, good_size);

    mtb_parser_init(&parser);
    assert(
        mtb_parser_feed(&parser, combined, bad_size + good_size, capture_packet, &capture)
        == 1u
    );
    assert(capture.count == 1u);
    assert(capture.last.sequence == 12u);
    assert(capture.last.message_type == 0x02u);
}

static void test_maximum_payload_and_short_output_buffer(void) {
    mtb_packet_t input = {0};
    uint8_t frame[MTB_MAX_FRAME_SIZE];
    size_t written = 0u;
    size_t index;

    input.version = MTB_PROTOCOL_VERSION;
    input.message_type = 0x30u;
    input.sequence = 0xFFFFu;
    input.length = MTB_MAX_PAYLOAD_SIZE;
    for (index = 0u; index < MTB_MAX_PAYLOAD_SIZE; ++index) {
        input.payload[index] = (uint8_t)(index & 0xFFu);
    }

    assert(mtb_encode_packet(&input, frame, sizeof(frame), &written));
    assert(written == MTB_MAX_FRAME_SIZE);
    assert(!mtb_encode_packet(&input, frame, sizeof(frame) - 1u, &written));
    assert(written == 0u);
}

int main(void) {
    test_crc8_atm_check_value();
    test_encode_and_decode_round_trip();
    test_fragmented_frames_and_noise();
    test_bad_crc_resynchronizes_to_next_packet();
    test_maximum_payload_and_short_output_buffer();
    puts("firmware protocol tests: OK");
    return 0;
}
