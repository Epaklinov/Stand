#ifndef MTB_SAFETY_POLICY_H
#define MTB_SAFETY_POLICY_H

#include <stdbool.h>
#include <stdint.h>

#include "mtb_messages.h"

#define MTB_ESC_FEEDBACK_MAX_AGE_MS 100u
#define MTB_SENSOR_FEEDBACK_MAX_AGE_MS 150u

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    MTB_ARM_RESULT_OK = 0,
    MTB_ARM_RESULT_INVALID = 1,
    MTB_ARM_RESULT_NOT_ARMED = 2,
    MTB_ARM_RESULT_SAFETY_INHIBIT = 3,
    MTB_ARM_RESULT_OUTPUT_DISABLED = 4,
    MTB_ARM_RESULT_REPLAY = 5,
    MTB_ARM_RESULT_HOST_DISCONNECTED = 6,
    MTB_ARM_RESULT_ALREADY_ARMED = 7
} mtb_arm_result_t;

typedef struct {
    bool host_connected;
    bool sensor_fault;
    bool hardware_estop_active;
    bool hardware_interlock_configured;
    bool communication_fault;
    bool safety_latched;
    uint64_t last_host_heartbeat_ms;
    bool throttle_lease_active;
    uint64_t throttle_lease_deadline_ms;
    uint32_t current_ma;
    int16_t temperature_centi_c;
} mtb_safety_input_t;

typedef struct {
    bool host_heartbeat_timeout;
    bool throttle_lease_timeout;
    bool overcurrent_trip;
    bool overtemperature_trip;
    bool latch_safety_fault;
    bool inhibit_output;
} mtb_safety_decision_t;

/*
 * Pure safety policy shared by ESP-IDF task and native host tests.
 * Threshold comparisons are strict (>), matching the system diagram.
 * A null input fails closed.
 */
bool mtb_safety_esc_feedback_is_fresh(
    bool feedback_valid,
    uint64_t now_ms,
    uint64_t last_feedback_ms,
    uint32_t max_age_ms
);

bool mtb_safety_sensor_feedback_is_fresh(
    bool feedback_valid,
    uint64_t now_ms,
    uint64_t last_sample_ms,
    uint32_t max_age_ms
);

mtb_safety_decision_t mtb_safety_evaluate(
    const mtb_safety_input_t *input,
    uint64_t now_ms,
    uint32_t heartbeat_timeout_ms,
    uint32_t overcurrent_trip_ma,
    int16_t overtemperature_trip_centi_c
);

mtb_arm_result_t mtb_safety_evaluate_arm(
    const mtb_safety_input_t *input,
    uint64_t now_ms,
    uint32_t heartbeat_timeout_ms,
    uint32_t overcurrent_trip_ma,
    int16_t overtemperature_trip_centi_c,
    bool esc_driver_ready,
    uint32_t nonce,
    uint32_t last_arm_nonce
);

uint8_t mtb_safety_evaluate_throttle(
    const mtb_safety_input_t *input,
    uint64_t now_ms,
    uint32_t heartbeat_timeout_ms,
    uint32_t overcurrent_trip_ma,
    int16_t overtemperature_trip_centi_c,
    bool armed,
    bool esc_driver_ready,
    const mtb_throttle_command_t *command,
    uint16_t last_command_id,
    bool last_command_id_valid
);

#ifdef __cplusplus
}
#endif

#endif
