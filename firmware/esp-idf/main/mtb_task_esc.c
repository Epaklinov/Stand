#include "mtb_tasks.h"

#include <stdbool.h>

#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/task.h"

#include "mtb_config.h"

static const char *TAG = "task_esc";

void mtb_task_esc(void *argument) {
    mtb_shared_state_t *state = (mtb_shared_state_t *)argument;
    mtb_shared_snapshot_t snapshot;
    TickType_t last_wake = xTaskGetTickCount();
    bool logged = false;

    for (;;) {
        mtb_shared_state_snapshot(state, &snapshot);

#if MTB_ESC_OUTPUT_IMPLEMENTED
#error "A verified ESC hardware driver must be added before enabling PWM output."
#else
        if (!logged) {
            ESP_LOGW(TAG, "ESC output is hard-disabled in this firmware build");
            logged = true;
        }
        if (snapshot.requested_throttle_permille != 0u) {
            mtb_shared_state_request_stop(state);
        }
        mtb_shared_state_set_esc_feedback(
            state,
            (uint64_t)(esp_timer_get_time() / 1000),
            0u,
            false
        );
#endif

        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(MTB_ESC_TASK_PERIOD_MS));
    }
}
