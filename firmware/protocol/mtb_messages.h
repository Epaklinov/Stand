#ifndef MTB_MESSAGES_H
#define MTB_MESSAGES_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define MTB_MSG_HELLO 0x01u
#define MTB_MSG_HELLO_ACK 0x02u
#define MTB_MSG_HEARTBEAT 0x03u
#define MTB_MSG_SET_THROTTLE 0x10u
#define MTB_MSG_STOP 0x11u
#define MTB_MSG_ARM 0x14u
#define MTB_MSG_DISARM 0x15u
#define MTB_MSG_TARE 0x12u
#define MTB_MSG_CALIBRATE 0x13u
#define MTB_MSG_TELEMETRY 0x30u
#define MTB_MSG_STATUS 0x31u
#define MTB_MSG_ERROR 0x7Fu

#define MTB_CAP_TELEMETRY (1u << 0)
#define MTB_CAP_STOP (1u << 1)
#define MTB_CAP_THROTTLE (1u << 2)
#define MTB_CAP_TARE (1u << 3)
#define MTB_CAP_CALIBRATE (1u << 4)
#define MTB_CAP_ARM (1u << 5)

#define MTB_STATUS_ESTOP_ACTIVE (1u << 0)
#define MTB_STATUS_ESC_OUTPUT_ACTIVE (1u << 1)
#define MTB_STATUS_SENSOR_FAULT (1u << 2)
#define MTB_STATUS_LINK_TIMEOUT (1u << 3)
#define MTB_STATUS_HARDWARE_INTERLOCK_UNCONFIGURED (1u << 4)
#define MTB_STATUS_SAFETY_LATCHED (1u << 5)
#define MTB_STATUS_ARMED (1u << 6)
#define MTB_STATUS_THROTTLE_LEASE_EXPIRED (1u << 7)

#define MTB_COMMAND_RESULT_OK 0u
#define MTB_COMMAND_RESULT_INVALID 1u
#define MTB_COMMAND_RESULT_NOT_ARMED 2u
#define MTB_COMMAND_RESULT_SAFETY_INHIBIT 3u
#define MTB_COMMAND_RESULT_OUTPUT_DISABLED 4u
#define MTB_COMMAND_RESULT_REPLAY 5u
#define MTB_COMMAND_RESULT_HOST_DISCONNECTED 6u
#define MTB_COMMAND_RESULT_ALREADY_ARMED 7u
#define MTB_COMMAND_RESULT_STOP_TIMEOUT 8u

#define MTB_HELLO_ACK_PAYLOAD_SIZE 4u
#define MTB_TELEMETRY_PAYLOAD_SIZE 32u
#define MTB_THROTTLE_COMMAND_PAYLOAD_SIZE 6u
#define MTB_STATUS_ACK_PAYLOAD_SIZE 6u
#define MTB_ARM_PAYLOAD_SIZE 4u
#define MTB_THROTTLE_MAX_PERMILLE 1000u
#define MTB_THROTTLE_MIN_LEASE_MS 50u
#define MTB_THROTTLE_MAX_LEASE_MS 250u

typedef struct {
    uint16_t command_id;
    uint16_t throttle_permille;
    uint16_t lease_ms;
} mtb_throttle_command_t;

typedef struct {
    uint16_t command_id;
    uint8_t result_code;
    uint8_t status_flags;
    uint16_t accepted_permille;
} mtb_status_ack_t;

typedef struct {
    uint32_t uptime_ms;
    uint16_t status_flags;
    uint16_t commanded_throttle_permille;
    uint16_t actual_throttle_permille;
    int32_t thrust_mg;
    uint32_t rpm;
    uint32_t bus_mv;
    uint32_t current_ma;
    int16_t temperature_centi_c;
    int32_t hx711_raw;
} mtb_telemetry_payload_t;

bool mtb_decode_arm_payload(
    const uint8_t *payload,
    size_t payload_length,
    uint32_t *nonce
);

bool mtb_decode_throttle_command(
    const uint8_t *payload,
    size_t payload_length,
    mtb_throttle_command_t *command
);

bool mtb_encode_status_ack_payload(
    const mtb_status_ack_t *ack,
    uint8_t *output,
    size_t output_capacity
);

bool mtb_encode_hello_ack_payload(
    uint8_t firmware_major,
    uint8_t firmware_minor,
    uint16_t capabilities,
    uint8_t *output,
    size_t output_capacity
);

bool mtb_encode_telemetry_payload(
    const mtb_telemetry_payload_t *telemetry,
    uint8_t *output,
    size_t output_capacity
);

#ifdef __cplusplus
}
#endif

#endif
