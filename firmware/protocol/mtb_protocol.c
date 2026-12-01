#include "mtb_protocol.h"

#include <string.h>

static uint16_t read_u16_le(const uint8_t *data) {
    return (uint16_t)data[0] | ((uint16_t)data[1] << 8);
}

static void write_u16_le(uint8_t *data, uint16_t value) {
    data[0] = (uint8_t)(value & 0xFFu);
    data[1] = (uint8_t)((value >> 8) & 0xFFu);
}

static void discard_prefix(mtb_parser_t *parser, size_t count) {
    if (count >= parser->used) {
        parser->used = 0u;
        return;
    }
    memmove(parser->buffer, parser->buffer + count, parser->used - count);
    parser->used -= count;
}

uint8_t mtb_crc8_atm(const uint8_t *data, size_t length) {
    uint8_t crc = 0u;
    size_t index;

    if (data == NULL && length > 0u) {
        return 0u;
    }

    for (index = 0u; index < length; ++index) {
        unsigned bit;
        crc ^= data[index];
        for (bit = 0u; bit < 8u; ++bit) {
            if ((crc & 0x80u) != 0u) {
                crc = (uint8_t)((crc << 1u) ^ 0x07u);
            } else {
                crc = (uint8_t)(crc << 1u);
            }
        }
    }
    return crc;
}

bool mtb_encode_packet(
    const mtb_packet_t *packet,
    uint8_t *output,
    size_t output_capacity,
    size_t *written
) {
    size_t frame_size;
    size_t body_size;

    if (written != NULL) {
        *written = 0u;
    }
    if (packet == NULL || output == NULL || packet->length > MTB_MAX_PAYLOAD_SIZE) {
        return false;
    }

    frame_size = MTB_FRAME_OVERHEAD + (size_t)packet->length;
    if (output_capacity < frame_size) {
        return false;
    }

    output[0] = MTB_MAGIC_0;
    output[1] = MTB_MAGIC_1;
    output[2] = packet->version;
    output[3] = packet->message_type;
    write_u16_le(output + 4, packet->sequence);
    write_u16_le(output + 6, packet->length);
    if (packet->length > 0u) {
        memcpy(output + 8, packet->payload, packet->length);
    }

    body_size = 6u + (size_t)packet->length;
    output[8u + packet->length] = mtb_crc8_atm(output + 2, body_size);
    if (written != NULL) {
        *written = frame_size;
    }
    return true;
}

void mtb_parser_init(mtb_parser_t *parser) {
    if (parser != NULL) {
        parser->used = 0u;
    }
}

static size_t parser_process(
    mtb_parser_t *parser,
    mtb_packet_callback_t callback,
    void *context
) {
    size_t decoded = 0u;

    for (;;) {
        size_t marker = 0u;
        size_t payload_length;
        size_t frame_size;
        size_t body_size;
        uint16_t length;
        uint8_t expected_crc;
        mtb_packet_t packet = {0};

        while (marker + 1u < parser->used) {
            if (
                parser->buffer[marker] == MTB_MAGIC_0
                && parser->buffer[marker + 1u] == MTB_MAGIC_1
            ) {
                break;
            }
            ++marker;
        }

        if (marker + 1u >= parser->used) {
            if (parser->used > 0u && parser->buffer[parser->used - 1u] == MTB_MAGIC_0) {
                parser->buffer[0] = MTB_MAGIC_0;
                parser->used = 1u;
            } else {
                parser->used = 0u;
            }
            return decoded;
        }

        if (marker > 0u) {
            discard_prefix(parser, marker);
        }
        if (parser->used < 8u) {
            return decoded;
        }

        length = read_u16_le(parser->buffer + 6);
        if (length > MTB_MAX_PAYLOAD_SIZE) {
            discard_prefix(parser, 1u);
            continue;
        }

        payload_length = (size_t)length;
        frame_size = MTB_FRAME_OVERHEAD + payload_length;
        if (parser->used < frame_size) {
            return decoded;
        }

        body_size = 6u + payload_length;
        expected_crc = mtb_crc8_atm(parser->buffer + 2, body_size);
        if (expected_crc != parser->buffer[frame_size - 1u]) {
            discard_prefix(parser, 1u);
            continue;
        }

        packet.version = parser->buffer[2];
        packet.message_type = parser->buffer[3];
        packet.sequence = read_u16_le(parser->buffer + 4);
        packet.length = length;
        if (payload_length > 0u) {
            memcpy(packet.payload, parser->buffer + 8, payload_length);
        }
        if (callback != NULL) {
            callback(&packet, context);
        }
        ++decoded;
        discard_prefix(parser, frame_size);
    }
}

size_t mtb_parser_feed(
    mtb_parser_t *parser,
    const uint8_t *data,
    size_t length,
    mtb_packet_callback_t callback,
    void *context
) {
    size_t index;
    size_t decoded = 0u;

    if (parser == NULL || (data == NULL && length > 0u)) {
        return 0u;
    }

    for (index = 0u; index < length; ++index) {
        if (parser->used >= MTB_MAX_FRAME_SIZE) {
            discard_prefix(parser, 1u);
        }
        parser->buffer[parser->used] = data[index];
        ++parser->used;
        decoded += parser_process(parser, callback, context);
    }
    return decoded;
}
