#include "esp_err.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "mtb_shared_state.h"
#include "mtb_tasks.h"

static const char *TAG = "mtb_main";
static mtb_shared_state_t s_shared_state;

void app_main(void) {
    ESP_ERROR_CHECK(mtb_shared_state_init(&s_shared_state));

    ESP_LOGW(TAG, "Motor Test Bench firmware skeleton starting");
    ESP_LOGW(TAG, "ESC PWM is compiled out; sensors and hardware E-Stop input are not configured");

    /* Safety receives the highest application priority. */
    configASSERT(xTaskCreate(mtb_task_safety, "task_safety", 4096,
                             &s_shared_state, 9, NULL) == pdPASS);
    configASSERT(xTaskCreate(mtb_task_serial, "task_serial", 6144,
                             &s_shared_state, 8, NULL) == pdPASS);
    configASSERT(xTaskCreate(mtb_task_esc, "task_esc", 3072,
                             &s_shared_state, 8, NULL) == pdPASS);
    configASSERT(xTaskCreate(mtb_task_sensors, "task_sensors", 4096,
                             &s_shared_state, 7, NULL) == pdPASS);
}
