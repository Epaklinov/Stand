#include "mtb_tasks.h"

#include "esp_err.h"
#include "esp_log.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/task.h"

#include "mtb_config.h"
#include "mtb_safety_policy.h"

static const char *TAG = "task_safety";

void mtb_task_safety(void *argument) {
    mtb_shared_state_t *state = (mtb_shared_state_t *)argument;
    TickType_t last_wake = xTaskGetTickCount();
    bool timeout_reported = false;
    bool interlock_reported = false;
    bool overcurrent_reported = false;
    bool overtemperature_reported = false;
    bool throttle_lease_reported = false;

    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));

    for (;;) {
        mtb_shared_snapshot_t snapshot;
        mtb_safety_input_t input;
        mtb_safety_decision_t decision;
        const uint64_t now_ms = (uint64_t)(esp_timer_get_time() / 1000);

        mtb_shared_state_snapshot(state, &snapshot);

        input.host_connected = snapshot.host_connected;
        input.sensor_fault = snapshot.sensor_fault
            || !mtb_safety_sensor_feedback_is_fresh(
                snapshot.sensor_feedback_valid,
                now_ms,
                snapshot.last_sensor_sample_ms,
                MTB_SENSOR_FEEDBACK_MAX_AGE_MS
            );
        input.hardware_estop_active = snapshot.hardware_estop_active;
        input.hardware_interlock_configured = snapshot.hardware_interlock_configured;
        input.communication_fault = snapshot.communication_fault;
        input.safety_latched = snapshot.safety_latched;
        input.last_host_heartbeat_ms = snapshot.last_host_heartbeat_ms;
        input.throttle_lease_active = snapshot.throttle_lease_active;
        input.throttle_lease_deadline_ms = snapshot.throttle_lease_deadline_ms;
        input.current_ma = snapshot.current_ma;
        input.temperature_centi_c = snapshot.temperature_centi_c;

        decision = mtb_safety_evaluate(
            &input,
            now_ms,
            CONFIG_MTB_HOST_HEARTBEAT_TIMEOUT_MS,
            MTB_OVERCURRENT_TRIP_MA,
            MTB_OVERTEMPERATURE_TRIP_CENTI_C
        );

        if (decision.host_heartbeat_timeout) {
            mtb_shared_state_on_link_timeout(state);
            if (!timeout_reported) {
                ESP_LOGE(TAG, "Host heartbeat timeout: safety fault latched, output inhibited");
                timeout_reported = true;
            }
        } else {
            timeout_reported = false;
        }

        if (decision.throttle_lease_timeout) {
            mtb_shared_state_on_throttle_lease_timeout(state);
            if (!throttle_lease_reported) {
                ESP_LOGE(TAG, "Throttle command lease expired; controller disarmed and output inhibited");
                throttle_lease_reported = true;
            }
        } else {
            throttle_lease_reported = false;
        }

        if (decision.overcurrent_trip) {
            if (!overcurrent_reported) {
                ESP_LOGE(TAG, "Overcurrent trip: %u mA exceeds %u mA",
                         (unsigned)snapshot.current_ma, (unsigned)MTB_OVERCURRENT_TRIP_MA);
                overcurrent_reported = true;
            }
        } else {
            overcurrent_reported = false;
        }

        if (decision.overtemperature_trip) {
            if (!overtemperature_reported) {
                ESP_LOGE(TAG, "Overtemperature trip: %d centi-C exceeds %d centi-C",
                         (int)snapshot.temperature_centi_c,
                         (int)MTB_OVERTEMPERATURE_TRIP_CENTI_C);
                overtemperature_reported = true;
            }
        } else {
            overtemperature_reported = false;
        }

        if (decision.latch_safety_fault && !snapshot.safety_latched) {
            mtb_shared_state_latch_safety_fault(state);
        }

        if (!snapshot.hardware_interlock_configured) {
            if (!interlock_reported) {
                ESP_LOGE(TAG, "Hardware E-Stop/interlock is not configured; ESC remains inhibited");
                interlock_reported = true;
            }
        } else {
            interlock_reported = false;
        }

        if (decision.inhibit_output) {
            mtb_shared_state_inhibit_output(state);
        }

        ESP_ERROR_CHECK(esp_task_wdt_reset());
        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(MTB_SAFETY_TASK_PERIOD_MS));
    }
}
