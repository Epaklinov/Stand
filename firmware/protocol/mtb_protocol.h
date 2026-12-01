#ifndef MTB_PROTOCOL_H
#define MTB_PROTOCOL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define MTB_PROTOCOL_VERSION 1u
#define MTB_MAGIC_0 0xAAu
#define MTB_MAGIC_1 0x55u
#define MTB_MAX_PAYLOAD_SIZE 1024u
#define MTB_FRAME_OVERHEAD 9u
#define MTB_MAX_FRAME_SIZE (MTB_FRAME_OVERHEAD + MTB_MAX_PAYLOAD_SIZE)

typedef struct {
    uint8_t version;
    uint8_t message_type;
    uint16_t sequence;
    uint16_t length;
    uint8_t payload[MTB_MAX_PAYLOAD_SIZE];
} mtb_packet_t;

typedef struct {
    uint8_t buffer[MTB_MAX_FRAME_SIZE];
    size_t used;
} mtb_parser_t;

typedef void (*mtb_packet_callback_t)(const mtb_packet_t *packet, void *context);

uint8_t mtb_crc8_atm(const uint8_t *data, size_t length);

bool mtb_encode_packet(
    const mtb_packet_t *packet,
    uint8_t *output,
    size_t output_capacity,
    size_t *written
);

void mtb_parser_init(mtb_parser_t *parser);

size_t mtb_parser_feed(
    mtb_parser_t *parser,
    const uint8_t *data,
    size_t length,
    mtb_packet_callback_t callback,
    void *context
);

#ifdef __cplusplus
}
#endif

#endif
