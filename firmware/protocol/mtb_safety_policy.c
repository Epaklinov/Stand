#include "mtb_safety_policy.h"

#include <stddef.h>


bool mtb_safety_esc_feedback_is_fresh(
    bool feedback_valid,
    uint64_t now_ms,
    uint64_t last_feedback_ms,
    uint32_t max_age_ms
) {
    return feedback_valid
        && now_ms >= last_feedback_ms
        && (now_ms - last_feedback_ms) <= max_age_ms;
}

bool mtb_safety_sensor_feedback_is_fresh(
    bool feedback_valid,
    uint64_t now_ms,
    uint64_t last_sample_ms,
    uint32_t max_age_ms
) {
    return feedback_valid
        && now_ms >= last_sample_ms
        && (now_ms - last_sample_ms) <= max_age_ms;
}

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

    decision.throttle_lease_timeout =
        input->throttle_lease_active
        && now_ms >= input->throttle_lease_deadline_ms;

    decision.overcurrent_trip = input->current_ma > overcurrent_trip_ma;
    decision.overtemperature_trip =
        input->temperature_centi_c > overtemperature_trip_centi_c;

    decision.latch_safety_fault =
        input->safety_latched
        || input->hardware_estop_active
        || decision.host_heartbeat_timeout
        || decision.throttle_lease_timeout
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
) {
    mtb_safety_decision_t safety;
    uint16_t command_delta;

    if (input == NULL || command == NULL) {
        return MTB_COMMAND_RESULT_INVALID;
    }
    if (
        command->throttle_permille > MTB_THROTTLE_MAX_PERMILLE
        || command->lease_ms < MTB_THROTTLE_MIN_LEASE_MS
        || command->lease_ms > MTB_THROTTLE_MAX_LEASE_MS
    ) {
        return MTB_COMMAND_RESULT_INVALID;
    }
    if (!input->host_connected) {
        return MTB_COMMAND_RESULT_HOST_DISCONNECTED;
    }
    if (!armed) {
        return MTB_COMMAND_RESULT_NOT_ARMED;
    }

    safety = mtb_safety_evaluate(
        input,
        now_ms,
        heartbeat_timeout_ms,
        overcurrent_trip_ma,
        overtemperature_trip_centi_c
    );
    if (safety.inhibit_output) {
        return MTB_COMMAND_RESULT_SAFETY_INHIBIT;
    }
    if (!esc_driver_ready) {
        return MTB_COMMAND_RESULT_OUTPUT_DISABLED;
    }

    if (last_command_id_valid) {
        command_delta = (uint16_t)(command->command_id - last_command_id);
        if (command_delta == 0u || command_delta >= 0x8000u) {
            return MTB_COMMAND_RESULT_REPLAY;
        }
    }

    return MTB_COMMAND_RESULT_OK;
}
