#include "mtb_safety_policy.h"

#include <stddef.h>

#include "mtb_messages.h"

mtb_safety_decision_t mtb_safety_evaluate(
    const mtb_safety_input_t *input,
    uint64_t now_ms,
    uint32_t heartbeat_timeout_ms,
    uint32_t overcurrent_trip_ma,
    int16_t overtemperature_trip_centi_c
) {
    mtb_safety_decision_t decision = {0};

    if (input == NULL) {
        decision.latch_safety_fault = true;
        decision.inhibit_output = true;
        return decision;
    }

    decision.host_heartbeat_timeout =
        input->host_connected
        && now_ms >= input->last_host_heartbeat_ms
        && (now_ms - input->last_host_heartbeat_ms) > heartbeat_timeout_ms;

    decision.overcurrent_trip = input->current_ma > overcurrent_trip_ma;
    decision.overtemperature_trip =
        input->temperature_centi_c > overtemperature_trip_centi_c;

    decision.latch_safety_fault =
        input->safety_latched
        || input->hardware_estop_active
        || decision.host_heartbeat_timeout
        || decision.overcurrent_trip
        || decision.overtemperature_trip;

    decision.inhibit_output =
        !input->host_connected
        || !input->hardware_interlock_configured
        || input->sensor_fault
        || input->hardware_estop_active
        || input->communication_fault
        || decision.latch_safety_fault;

    return decision;
}


mtb_arm_result_t mtb_safety_evaluate_arm(
    const mtb_safety_input_t *input,
    uint64_t now_ms,
    uint32_t heartbeat_timeout_ms,
    uint32_t overcurrent_trip_ma,
    int16_t overtemperature_trip_centi_c,
    bool esc_driver_ready,
    uint32_t nonce,
    uint32_t last_arm_nonce
) {
    mtb_safety_decision_t safety;

    if (input == NULL || nonce == 0u) {
        return MTB_ARM_RESULT_INVALID;
    }
    if (!input->host_connected) {
        return MTB_ARM_RESULT_HOST_DISCONNECTED;
    }

    safety = mtb_safety_evaluate(
        input,
        now_ms,
        heartbeat_timeout_ms,
        overcurrent_trip_ma,
        overtemperature_trip_centi_c
    );
    if (safety.inhibit_output) {
        return MTB_ARM_RESULT_SAFETY_INHIBIT;
    }
    if (!esc_driver_ready) {
        return MTB_ARM_RESULT_OUTPUT_DISABLED;
    }
    if (nonce == last_arm_nonce) {
        return MTB_ARM_RESULT_REPLAY;
    }
    return MTB_ARM_RESULT_OK;
}
