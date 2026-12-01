#ifndef MTB_SHARED_STATE_H
#define MTB_SHARED_STATE_H

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "mtb_messages.h"

typedef struct {
    bool host_connected;
    bool sensor_fault;
    bool hardware_estop_active;
    bool hardware_interlock_configured;
    bool communication_fault;
    bool safety_latched;
    bool esc_output_active;
    uint16_t requested_throttle_permille;
    uint16_t actual_throttle_permille;
    uint64_t last_host_heartbeat_ms;
    int32_t thrust_mg;
    uint32_t rpm;
    uint32_t bus_mv;
    uint32_t current_ma;
    int16_t temperature_centi_c;
    int32_t hx711_raw;
} mtb_shared_snapshot_t;

typedef struct {
    bool sensor_fault;
    int32_t thrust_mg;
    uint32_t rpm;
    uint32_t bus_mv;
    uint32_t current_ma;
    int16_t temperature_centi_c;
    int32_t hx711_raw;
} mtb_sensor_sample_t;

typedef struct {
    SemaphoreHandle_t mutex;
    mtb_shared_snapshot_t value;
} mtb_shared_state_t;

esp_err_t mtb_shared_state_init(mtb_shared_state_t *state);
void mtb_shared_state_snapshot(mtb_shared_state_t *state, mtb_shared_snapshot_t *out);

void mtb_shared_state_on_hello(mtb_shared_state_t *state, uint64_t now_ms);
void mtb_shared_state_on_heartbeat(mtb_shared_state_t *state, uint64_t now_ms);
void mtb_shared_state_request_stop(mtb_shared_state_t *state);
void mtb_shared_state_on_link_timeout(mtb_shared_state_t *state);
void mtb_shared_state_latch_hardware_estop(mtb_shared_state_t *state);
void mtb_shared_state_latch_safety_fault(mtb_shared_state_t *state);
void mtb_shared_state_inhibit_output(mtb_shared_state_t *state);
void mtb_shared_state_publish_sensors(
    mtb_shared_state_t *state,
    const mtb_sensor_sample_t *sample
);
void mtb_shared_state_set_esc_feedback(
    mtb_shared_state_t *state,
    uint16_t actual_throttle_permille,
    bool output_active
);

#endif
