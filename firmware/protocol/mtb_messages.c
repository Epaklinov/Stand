#include "mtb_messages.h"

static void write_u16_le(uint8_t *output, uint16_t value) {
    output[0] = (uint8_t)(value & 0xFFu);
    output[1] = (uint8_t)((value >> 8u) & 0xFFu);
}

static void write_u32_le(uint8_t *output, uint32_t value) {
    output[0] = (uint8_t)(value & 0xFFu);
    output[1] = (uint8_t)((value >> 8u) & 0xFFu);
    output[2] = (uint8_t)((value >> 16u) & 0xFFu);
    output[3] = (uint8_t)((value >> 24u) & 0xFFu);
}

bool mtb_encode_hello_ack_payload(
    uint8_t firmware_major,
    uint8_t firmware_minor,
    uint16_t capabilities,
    uint8_t *output,
    size_t output_capacity
) {
    if (output == NULL || output_capacity < MTB_HELLO_ACK_PAYLOAD_SIZE) {
        return false;
    }

    output[0] = firmware_major;
    output[1] = firmware_minor;
    write_u16_le(output + 2u, capabilities);
    return true;
}

bool mtb_encode_telemetry_payload(
    const mtb_telemetry_payload_t *telemetry,
    uint8_t *output,
    size_t output_capacity
) {
    if (telemetry == NULL || output == NULL || output_capacity < MTB_TELEMETRY_PAYLOAD_SIZE) {
        return false;
    }

    write_u32_le(output + 0u, telemetry->uptime_ms);
    write_u16_le(output + 4u, telemetry->status_flags);
    write_u16_le(output + 6u, telemetry->commanded_throttle_permille);
    write_u16_le(output + 8u, telemetry->actual_throttle_permille);
    write_u32_le(output + 10u, (uint32_t)telemetry->thrust_mg);
    write_u32_le(output + 14u, telemetry->rpm);
    write_u32_le(output + 18u, telemetry->bus_mv);
    write_u32_le(output + 22u, telemetry->current_ma);
    write_u16_le(output + 26u, (uint16_t)telemetry->temperature_centi_c);
    write_u32_le(output + 28u, (uint32_t)telemetry->hx711_raw);
    return true;
}
