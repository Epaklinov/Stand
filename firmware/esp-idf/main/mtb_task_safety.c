#include "mtb_tasks.h"

#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/task.h"

#include "mtb_config.h"

static const char *TAG = "task_safety";

void mtb_task_safety(void *argument) {
    mtb_shared_state_t *state = (mtb_shared_state_t *)argument;
    TickType_t last_wake = xTaskGetTickCount();
    bool timeout_reported = false;
    bool interlock_reported = false;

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

        if (!snapshot.hardware_interlock_configured) {
            mtb_shared_state_inhibit_output(state);
            if (!interlock_reported) {
                ESP_LOGE(TAG, "Hardware E-Stop/interlock is not configured; ESC remains inhibited");
                interlock_reported = true;
            }
        }

        if (snapshot.hardware_estop_active || snapshot.sensor_fault || snapshot.communication_fault) {
            mtb_shared_state_inhibit_output(state);
        }

        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(MTB_SAFETY_TASK_PERIOD_MS));
    }
}
