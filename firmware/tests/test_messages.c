#include "mtb_messages.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

static void test_arm_payload_decode(void) {
    const uint8_t valid_payload[MTB_ARM_PAYLOAD_SIZE] = {
        0x78u, 0x56u, 0x34u, 0x12u
    };
    uint32_t nonce = 0u;

    assert(mtb_decode_arm_payload(valid_payload, sizeof(valid_payload), &nonce));
    assert(nonce == 0x12345678u);
    assert(!mtb_decode_arm_payload(valid_payload, 3u, &nonce));

    const uint8_t zero_nonce[MTB_ARM_PAYLOAD_SIZE] = {0};
    assert(!mtb_decode_arm_payload(zero_nonce, sizeof(zero_nonce), &nonce));
}

static void test_throttle_command_decode_matches_python_golden_vector(void) {
    const uint8_t golden[MTB_THROTTLE_COMMAND_PAYLOAD_SIZE] = {
        0x34u, 0x12u, 0xEEu, 0x02u, 0xFAu, 0x00u
    };
    mtb_throttle_command_t command = {0};

    assert(mtb_decode_throttle_command(golden, sizeof(golden), &command));
    assert(command.command_id == 0x1234u);
    assert(command.throttle_permille == 750u);
    assert(command.lease_ms == 250u);

    assert(!mtb_decode_throttle_command(golden, 5u, &command));

    uint8_t invalid_target[MTB_THROTTLE_COMMAND_PAYLOAD_SIZE] = {
        0x01u, 0x00u, 0xE9u, 0x03u, 0xFAu, 0x00u
    };
    assert(!mtb_decode_throttle_command(
        invalid_target, sizeof(invalid_target), &command
    ));

    uint8_t invalid_lease[MTB_THROTTLE_COMMAND_PAYLOAD_SIZE] = {
        0x01u, 0x00u, 0xF4u, 0x01u, 0x31u, 0x00u
    };
    assert(!mtb_decode_throttle_command(
        invalid_lease, sizeof(invalid_lease), &command
    ));
}

static void test_status_ack_encoding(void) {
    const mtb_status_ack_t ack = {
        .command_id = 0x1234u,
        .result_code = 0u,
        .status_flags = 0x03u,
        .accepted_permille = 750u,
    };
    uint8_t payload[MTB_STATUS_ACK_PAYLOAD_SIZE] = {0};

    assert(mtb_encode_status_ack_payload(&ack, payload, sizeof(payload)));
    assert(memcmp(payload, (uint8_t[]){0x34u, 0x12u, 0u, 3u, 0xEEu, 0x02u}, 6u) == 0);
    assert(!mtb_encode_status_ack_payload(&ack, payload, 5u));
}

static void test_hello_ack_encoding(void) {
    uint8_t payload[MTB_HELLO_ACK_PAYLOAD_SIZE] = {0};

    assert(mtb_encode_hello_ack_payload(1u, 2u, MTB_CAP_TELEMETRY | MTB_CAP_STOP,
                                        payload, sizeof(payload)));
    assert(payload[0] == 1u);
    assert(payload[1] == 2u);
    assert(payload[2] == 0x03u);
    assert(payload[3] == 0x00u);
    assert(!mtb_encode_hello_ack_payload(1u, 2u, 0u, payload, 3u));
}

static void test_telemetry_payload_matches_wire_contract(void) {
    const mtb_telemetry_payload_t telemetry = {
        .uptime_ms = 0x12345678u,
        .status_flags = 0x0005u,
        .commanded_throttle_permille = 500u,
        .actual_throttle_permille = 450u,
        .thrust_mg = 125500,
        .rpm = 12000u,
        .bus_mv = 24000u,
        .current_ma = 3000u,
        .temperature_centi_c = 3750,
        .hx711_raw = -12345,
    };
    uint8_t payload[MTB_TELEMETRY_PAYLOAD_SIZE] = {0};

    assert(mtb_encode_telemetry_payload(&telemetry, payload, sizeof(payload)));
    assert(payload[0] == 0x78u && payload[1] == 0x56u);
    assert(payload[2] == 0x34u && payload[3] == 0x12u);
    assert(payload[4] == 0x05u && payload[5] == 0x00u);
    assert(payload[6] == 0xF4u && payload[7] == 0x01u);
    assert(payload[8] == 0xC2u && payload[9] == 0x01u);
    assert(payload[10] == 0x3Cu && payload[11] == 0xEAu);
    assert(payload[14] == 0xE0u && payload[15] == 0x2Eu);
    assert(payload[18] == 0xC0u && payload[19] == 0x5Du);
    assert(payload[22] == 0xB8u && payload[23] == 0x0Bu);
    assert(payload[26] == 0xA6u && payload[27] == 0x0Eu);
    assert(payload[28] == 0xC7u && payload[29] == 0xCFu);
    assert(payload[30] == 0xFFu && payload[31] == 0xFFu);
    assert(!mtb_encode_telemetry_payload(&telemetry, payload, 31u));
}

int main(void) {
    test_hello_ack_encoding();
    test_telemetry_payload_matches_wire_contract();
    test_throttle_command_decode_matches_python_golden_vector();
    test_status_ack_encoding();
    test_arm_payload_decode();
    puts("firmware message payload tests: OK");
    return 0;
}
