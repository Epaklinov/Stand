#include "mtb_tasks.h"

#include <string.h>

#include "esp_log.h"
#include "freertos/task.h"

#include "mtb_config.h"

static const char *TAG = "task_sensors";

void mtb_task_sensors(void *argument) {
    mtb_shared_state_t *state = (mtb_shared_state_t *)argument;
    TickType_t last_wake = xTaskGetTickCount();

    ESP_LOGW(TAG, "Sensor backend is disabled: no sensor GPIO/I2C mapping was confirmed");

    for (;;) {
        mtb_sensor_sample_t sample;
        memset(&sample, 0, sizeof(sample));

        /*
         * Hardware drivers intentionally not instantiated.
         * Zero values are marked invalid; they must never be treated as measurements.
         * Add INA226/HX711/MLX90614/TCRT5000 drivers only after the actual wiring is verified.
         */
        sample.sensor_fault = (MTB_SENSOR_BACKEND_IMPLEMENTED == 0);
        mtb_shared_state_publish_sensors(state, &sample);

        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(MTB_SENSOR_PERIOD_MS));
    }
}
