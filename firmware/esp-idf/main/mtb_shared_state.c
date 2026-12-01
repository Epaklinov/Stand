#include "mtb_shared_state.h"

#include <string.h>

#include "esp_timer.h"
#include "mtb_safety_policy.h"

esp_err_t mtb_shared_state_init(mtb_shared_state_t *state) {
    if (state == NULL) {
        return ESP_ERR_INVALID_ARG;
    }

    memset(state, 0, sizeof(*state));
    state->mutex = xSemaphoreCreateMutex();
    if (state->mutex == NULL) {
        return ESP_ERR_NO_MEM;
    }

    /* No sensor driver or hardware interlock is configured in this build. */
    state->value.sensor_fault = true;
    state->value.hardware_interlock_configured = false;
    state->value.esc_output_active = false;
    return ESP_OK;
}

void mtb_shared_state_snapshot(mtb_shared_state_t *state, mtb_shared_snapshot_t *out) {
    if (state == NULL || out == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        *out = state->value;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_on_hello(mtb_shared_state_t *state, uint64_t now_ms) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.host_connected = true;
        state->value.communication_fault = false;
        state->value.last_host_heartbeat_ms = now_ms;
        /* HELLO is not an E-Stop acknowledgement and never clears hardware faults. */
        state->value.requested_throttle_permille = 0u;
        state->value.armed = false;
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        state->value.throttle_command_id_valid = false;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_on_heartbeat(mtb_shared_state_t *state, uint64_t now_ms) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        if (state->value.host_connected) {
            state->value.last_host_heartbeat_ms = now_ms;
            state->value.communication_fault = false;
        }
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_request_stop(mtb_shared_state_t *state) {
    mtb_shared_state_disarm(state);
}

void mtb_shared_state_disarm(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_on_throttle_lease_timeout(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        state->value.throttle_lease_expired = true;
        state->value.safety_latched = true;
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        xSemaphoreGive(state->mutex);
    }
}

uint8_t mtb_shared_state_apply_throttle_command(
    mtb_shared_state_t *state,
    const mtb_throttle_command_t *command,
    uint64_t now_ms,
    uint32_t heartbeat_timeout_ms,
    uint32_t overcurrent_trip_ma,
    int16_t overtemperature_trip_centi_c,
    bool esc_driver_ready
) {
    mtb_safety_input_t input;
    mtb_safety_decision_t safety;
    uint8_t result;

    if (state == NULL || state->mutex == NULL || command == NULL) {
        return MTB_COMMAND_RESULT_INVALID;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) != pdTRUE) {
        return MTB_COMMAND_RESULT_SAFETY_INHIBIT;
    }

    /* Use a timestamp captured under the mutex to avoid racing newer feedback. */
    now_ms = (uint64_t)(esp_timer_get_time() / 1000);

    input.host_connected = state->value.host_connected;
    const bool sensor_feedback_fresh = mtb_safety_sensor_feedback_is_fresh(
        state->value.sensor_feedback_valid,
        now_ms,
        state->value.last_sensor_sample_ms,
        MTB_SENSOR_FEEDBACK_MAX_AGE_MS
    );
    input.sensor_fault = state->value.sensor_fault || !sensor_feedback_fresh;
    input.hardware_estop_active = state->value.hardware_estop_active;
    input.hardware_interlock_configured = state->value.hardware_interlock_configured;
    input.communication_fault = state->value.communication_fault;
    input.safety_latched = state->value.safety_latched;
    input.last_host_heartbeat_ms = state->value.last_host_heartbeat_ms;
    input.throttle_lease_active = state->value.throttle_lease_active;
    input.throttle_lease_deadline_ms = state->value.throttle_lease_deadline_ms;
    input.current_ma = state->value.current_ma;
    input.temperature_centi_c = state->value.temperature_centi_c;

    const bool esc_feedback_fresh = mtb_safety_esc_feedback_is_fresh(
        state->value.esc_feedback_valid,
        now_ms,
        state->value.last_esc_feedback_ms,
        MTB_ESC_FEEDBACK_MAX_AGE_MS
    );

    safety = mtb_safety_evaluate(
        &input,
        now_ms,
        heartbeat_timeout_ms,
        overcurrent_trip_ma,
        overtemperature_trip_centi_c
    );
    if (!esc_feedback_fresh) {
        state->value.safety_latched = true;
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        result = MTB_COMMAND_RESULT_SAFETY_INHIBIT;
    } else if (safety.throttle_lease_timeout) {
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        state->value.throttle_lease_expired = true;
        state->value.safety_latched = true;
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        result = MTB_COMMAND_RESULT_SAFETY_INHIBIT;
    } else {
        result = mtb_safety_evaluate_throttle(
            &input,
            now_ms,
            heartbeat_timeout_ms,
            overcurrent_trip_ma,
            overtemperature_trip_centi_c,
            state->value.armed,
            esc_driver_ready,
            command,
            state->value.last_throttle_command_id,
            state->value.throttle_command_id_valid
        );
        if (
            result == MTB_COMMAND_RESULT_SAFETY_INHIBIT
            || result == MTB_COMMAND_RESULT_OUTPUT_DISABLED
        ) {
            if (safety.latch_safety_fault) {
                state->value.safety_latched = true;
            }
            state->value.armed = false;
            state->value.requested_throttle_permille = 0u;
            state->value.throttle_lease_active = false;
            state->value.throttle_lease_deadline_ms = 0u;
        }
    }
    if (result == MTB_COMMAND_RESULT_OK) {
        state->value.last_throttle_command_id = command->command_id;
        state->value.throttle_command_id_valid = true;
        state->value.requested_throttle_permille = command->throttle_permille;
        state->value.throttle_lease_active = command->throttle_permille > 0u;
        state->value.throttle_lease_deadline_ms = command->throttle_permille > 0u
            ? now_ms + command->lease_ms
            : 0u;
    }

    xSemaphoreGive(state->mutex);
    return result;
}

uint8_t mtb_shared_state_try_arm(
    mtb_shared_state_t *state,
    uint32_t nonce,
    uint64_t now_ms,
    uint32_t heartbeat_timeout_ms,
    uint32_t overcurrent_trip_ma,
    int16_t overtemperature_trip_centi_c,
    bool esc_driver_ready
) {
    mtb_safety_input_t input;
    mtb_safety_decision_t safety;
    mtb_arm_result_t result;

    if (state == NULL || state->mutex == NULL) {
        return MTB_COMMAND_RESULT_INVALID;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) != pdTRUE) {
        return MTB_COMMAND_RESULT_SAFETY_INHIBIT;
    }

    /* Use a timestamp captured under the mutex to avoid racing newer feedback. */
    now_ms = (uint64_t)(esp_timer_get_time() / 1000);

    input.host_connected = state->value.host_connected;
    const bool sensor_feedback_fresh = mtb_safety_sensor_feedback_is_fresh(
        state->value.sensor_feedback_valid,
        now_ms,
        state->value.last_sensor_sample_ms,
        MTB_SENSOR_FEEDBACK_MAX_AGE_MS
    );
    input.sensor_fault = state->value.sensor_fault || !sensor_feedback_fresh;
    input.hardware_estop_active = state->value.hardware_estop_active;
    input.hardware_interlock_configured = state->value.hardware_interlock_configured;
    input.communication_fault = state->value.communication_fault;
    input.safety_latched = state->value.safety_latched;
    input.last_host_heartbeat_ms = state->value.last_host_heartbeat_ms;
    input.throttle_lease_active = state->value.throttle_lease_active;
    input.throttle_lease_deadline_ms = state->value.throttle_lease_deadline_ms;
    input.current_ma = state->value.current_ma;
    input.temperature_centi_c = state->value.temperature_centi_c;

    safety = mtb_safety_evaluate(
        &input,
        now_ms,
        heartbeat_timeout_ms,
        overcurrent_trip_ma,
        overtemperature_trip_centi_c
    );

    const bool esc_feedback_fresh = mtb_safety_esc_feedback_is_fresh(
        state->value.esc_feedback_valid,
        now_ms,
        state->value.last_esc_feedback_ms,
        MTB_ESC_FEEDBACK_MAX_AGE_MS
    );

    if (!esc_feedback_fresh) {
        state->value.safety_latched = true;
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        result = MTB_ARM_RESULT_SAFETY_INHIBIT;
    } else if (safety.throttle_lease_timeout) {
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        state->value.throttle_lease_expired = true;
        state->value.safety_latched = true;
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        result = MTB_ARM_RESULT_SAFETY_INHIBIT;
    } else if (safety.inhibit_output) {
        result = MTB_ARM_RESULT_SAFETY_INHIBIT;
    } else if (state->value.armed) {
        xSemaphoreGive(state->mutex);
        return MTB_COMMAND_RESULT_ALREADY_ARMED;
    } else if (
        state->value.esc_output_active
        || state->value.actual_throttle_permille > 0u
    ) {
        result = MTB_ARM_RESULT_SAFETY_INHIBIT;
    } else {
        result = mtb_safety_evaluate_arm(
            &input,
            now_ms,
            heartbeat_timeout_ms,
            overcurrent_trip_ma,
            overtemperature_trip_centi_c,
            esc_driver_ready,
            nonce,
            state->value.last_arm_nonce
        );
    }

    if (result == MTB_ARM_RESULT_OK) {
        state->value.armed = true;
        state->value.last_arm_nonce = nonce;
        state->value.requested_throttle_permille = 0u;
    } else if (
        result != MTB_ARM_RESULT_REPLAY
        && result != MTB_ARM_RESULT_INVALID
    ) {
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
    }

    xSemaphoreGive(state->mutex);
    return (uint8_t)result;
}

void mtb_shared_state_on_link_timeout(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.host_connected = false;
        state->value.communication_fault = true;
        state->value.safety_latched = true;
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_latch_hardware_estop(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.hardware_estop_active = true;
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_latch_safety_fault(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.safety_latched = true;
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_inhibit_output(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.armed = false;
        state->value.requested_throttle_permille = 0u;
        state->value.throttle_lease_active = false;
        state->value.throttle_lease_deadline_ms = 0u;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_publish_sensors(
    mtb_shared_state_t *state,
    uint64_t now_ms,
    const mtb_sensor_sample_t *sample
) {
    if (state == NULL || sample == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.sensor_fault = sample->sensor_fault;
        state->value.sensor_feedback_valid = !sample->sensor_fault;
        state->value.last_sensor_sample_ms = now_ms;
        state->value.thrust_mg = sample->thrust_mg;
        state->value.rpm = sample->rpm;
        state->value.bus_mv = sample->bus_mv;
        state->value.current_ma = sample->current_ma;
        state->value.temperature_centi_c = sample->temperature_centi_c;
        state->value.hx711_raw = sample->hx711_raw;
        if (sample->sensor_fault) {
            state->value.armed = false;
            state->value.requested_throttle_permille = 0u;
            state->value.throttle_lease_active = false;
            state->value.throttle_lease_deadline_ms = 0u;
        }
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_set_esc_feedback(
    mtb_shared_state_t *state,
    uint64_t now_ms,
    uint16_t actual_throttle_permille,
    bool output_active
) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        if (
            state->value.throttle_lease_active
            && now_ms >= state->value.throttle_lease_deadline_ms
        ) {
            state->value.throttle_lease_active = false;
            state->value.throttle_lease_expired = true;
            state->value.safety_latched = true;
            state->value.armed = false;
            state->value.requested_throttle_permille = 0u;
            state->value.throttle_lease_deadline_ms = 0u;
        }

        /*
         * Keep reporting the driver's real ramp-down feedback after DISARM.
         * STOP/DISARM waits for output-off; only timeout or a separate safety
         * fault latches an error.
         */
        state->value.actual_throttle_permille = actual_throttle_permille;
        state->value.esc_output_active = output_active;
        state->value.esc_feedback_valid = true;
        state->value.last_esc_feedback_ms = now_ms;
        xSemaphoreGive(state->mutex);
    }
}
