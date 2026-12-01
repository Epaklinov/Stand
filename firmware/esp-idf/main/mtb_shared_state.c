#include "mtb_shared_state.h"

#include <string.h>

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
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.requested_throttle_permille = 0u;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_on_link_timeout(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.host_connected = false;
        state->value.communication_fault = true;
        state->value.safety_latched = true;
        state->value.requested_throttle_permille = 0u;
        state->value.actual_throttle_permille = 0u;
        state->value.esc_output_active = false;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_latch_hardware_estop(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.hardware_estop_active = true;
        state->value.requested_throttle_permille = 0u;
        state->value.actual_throttle_permille = 0u;
        state->value.esc_output_active = false;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_latch_safety_fault(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.safety_latched = true;
        state->value.requested_throttle_permille = 0u;
        state->value.actual_throttle_permille = 0u;
        state->value.esc_output_active = false;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_inhibit_output(mtb_shared_state_t *state) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.requested_throttle_permille = 0u;
        state->value.actual_throttle_permille = 0u;
        state->value.esc_output_active = false;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_publish_sensors(
    mtb_shared_state_t *state,
    const mtb_sensor_sample_t *sample
) {
    if (state == NULL || sample == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.sensor_fault = sample->sensor_fault;
        state->value.thrust_mg = sample->thrust_mg;
        state->value.rpm = sample->rpm;
        state->value.bus_mv = sample->bus_mv;
        state->value.current_ma = sample->current_ma;
        state->value.temperature_centi_c = sample->temperature_centi_c;
        state->value.hx711_raw = sample->hx711_raw;
        xSemaphoreGive(state->mutex);
    }
}

void mtb_shared_state_set_esc_feedback(
    mtb_shared_state_t *state,
    uint16_t actual_throttle_permille,
    bool output_active
) {
    if (state == NULL || state->mutex == NULL) {
        return;
    }
    if (xSemaphoreTake(state->mutex, portMAX_DELAY) == pdTRUE) {
        state->value.actual_throttle_permille = actual_throttle_permille;
        state->value.esc_output_active = output_active;
        xSemaphoreGive(state->mutex);
    }
}
