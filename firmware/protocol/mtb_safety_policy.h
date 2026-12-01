#ifndef MTB_SAFETY_POLICY_H
#define MTB_SAFETY_POLICY_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    bool host_connected;
    bool sensor_fault;
    bool hardware_estop_active;
    bool hardware_interlock_configured;
    bool communication_fault;
    bool safety_latched;
    uint64_t last_host_heartbeat_ms;
    uint32_t current_ma;
    int16_t temperature_centi_c;
} mtb_safety_input_t;

typedef struct {
    bool host_heartbeat_timeout;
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
mtb_safety_decision_t mtb_safety_evaluate(
    const mtb_safety_input_t *input,
    uint64_t now_ms,
    uint32_t heartbeat_timeout_ms,
    uint32_t overcurrent_trip_ma,
    int16_t overtemperature_trip_centi_c
);

#ifdef __cplusplus
}
#endif

#endif
