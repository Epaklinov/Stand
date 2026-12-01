#include "mtb_tasks.h"

#include "esp_err.h"
#include "esp_log.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/task.h"

#include "mtb_config.h"

static const char *TAG = "task_safety";

void mtb_task_safety(void *argument) {
    mtb_shared_state_t *state = (mtb_shared_state_t *)argument;
    TickType_t last_wake = xTaskGetTickCount();
    bool timeout_reported = false;
    bool interlock_reported = false;
    bool overcurrent_reported = false;
    bool overtemperature_reported = false;

    ESP_ERROR_CHECK(esp_task_wdt_add(NULL));

    for (;;) {
        mtb_shared_snapshot_t snapshot;
        mtb_shared_state_snapshot(state, &snapshot);
        const uint64_t now_ms = (uint64_t)(esp_timer_get_time() / 1000);

        if (
            snapshot.host_connected
            && now_ms - snapshot.last_host_heartbeat_ms
                > CONFIG_MTB_HOST_HEARTBEAT_TIMEOUT_MS
        ) {
            mtb_shared_state_on_link_timeout(state);
            if (!timeout_reported) {
                ESP_LOGE(TAG, "Host heartbeat timeout: requested throttle forced to zero");
                timeout_reported = true;
            }
        } else if (snapshot.host_connected) {
            timeout_reported = false;
        }

        if (snapshot.current_ma > MTB_OVERCURRENT_TRIP_MA) {
            mtb_shared_state_latch_safety_fault(state);
            if (!overcurrent_reported) {
                ESP_LOGE(TAG, "Overcurrent trip: %u mA exceeds %u mA",
                         (unsigned)snapshot.current_ma, (unsigned)MTB_OVERCURRENT_TRIP_MA);
                overcurrent_reported = true;
            }
        }

        if (snapshot.temperature_centi_c > MTB_OVERTEMPERATURE_TRIP_CENTI_C) {
            mtb_shared_state_latch_safety_fault(state);
            if (!overtemperature_reported) {
                ESP_LOGE(TAG, "Overtemperature trip: %d centi-C exceeds %d centi-C",
                         (int)snapshot.temperature_centi_c,
                         (int)MTB_OVERTEMPERATURE_TRIP_CENTI_C);
                overtemperature_reported = true;
            }
        }

        if (snapshot.hardware_estop_active) {
            mtb_shared_state_latch_safety_fault(state);
        }

        if (!snapshot.hardware_interlock_configured) {
            mtb_shared_state_inhibit_output(state);
            if (!interlock_reported) {
                ESP_LOGE(TAG, "Hardware E-Stop/interlock is not configured; ESC remains inhibited");
                interlock_reported = true;
            }
        }

        if (
            snapshot.hardware_estop_active || snapshot.sensor_fault
            || snapshot.communication_fault || snapshot.safety_latched
        ) {
            mtb_shared_state_inhibit_output(state);
        }

        ESP_ERROR_CHECK(esp_task_wdt_reset());
        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(MTB_SAFETY_TASK_PERIOD_MS));
    }
}
