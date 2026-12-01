#include "mtb_tasks.h"

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "driver/uart.h"
#include "esp_err.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "mtb_config.h"
#include "mtb_messages.h"
#include "mtb_protocol.h"

static const char *TAG = "task_serial";

typedef struct {
    mtb_shared_state_t *shared;
    uint16_t tx_sequence;
    uint16_t last_host_sequence;
    bool host_sequence_valid;
} mtb_serial_context_t;

static uint64_t now_ms(void) {
    return (uint64_t)(esp_timer_get_time() / 1000);
}

static bool accept_host_sequence(mtb_serial_context_t *context, uint16_t sequence) {
    if (!context->host_sequence_valid) {
        context->last_host_sequence = sequence;
        context->host_sequence_valid = true;
        return true;
    }

    const uint16_t delta = (uint16_t)(sequence - context->last_host_sequence);
    if (delta == 0u || delta >= 0x8000u) {
        return false;
    }

    context->last_host_sequence = sequence;
    return true;
}

static void send_packet(
    mtb_serial_context_t *context,
    uint8_t message_type,
    const uint8_t *payload,
    size_t payload_length
) {
    mtb_packet_t packet = {0};
    uint8_t frame[MTB_FRAME_OVERHEAD + MTB_MAX_PAYLOAD_SIZE];
    size_t frame_length = 0u;

    if (payload_length > MTB_MAX_PAYLOAD_SIZE) {
        return;
    }

    packet.version = MTB_PROTOCOL_VERSION;
    packet.message_type = message_type;
    context->tx_sequence = (uint16_t)(context->tx_sequence + 1u);
    packet.sequence = context->tx_sequence;
    packet.length = (uint16_t)payload_length;
    if (payload_length > 0u && payload != NULL) {
        memcpy(packet.payload, payload, payload_length);
    }

    if (!mtb_encode_packet(&packet, frame, sizeof(frame), &frame_length)) {
        ESP_LOGE(TAG, "Failed to encode packet type=0x%02X", message_type);
        return;
    }

    const int written = uart_write_bytes(MTB_UART_PORT, (const char *)frame, frame_length);
    if (written != (int)frame_length) {
        ESP_LOGW(TAG, "UART write incomplete: %d of %u bytes", written, (unsigned)frame_length);
    }
}

static void send_error(mtb_serial_context_t *context, const char *message) {
    const size_t length = strnlen(message, 200u);
    send_packet(context, MTB_MSG_ERROR, (const uint8_t *)message, length);
}

static void send_status_ack(
    mtb_serial_context_t *context,
    uint16_t command_id,
    uint8_t result_code,
    uint8_t status_flags,
    uint16_t accepted_permille
) {
    mtb_status_ack_t ack = {
        .command_id = command_id,
        .result_code = result_code,
        .status_flags = status_flags,
        .accepted_permille = accepted_permille,
    };
    uint8_t payload[MTB_STATUS_ACK_PAYLOAD_SIZE] = {0};

    if (!mtb_encode_status_ack_payload(&ack, payload, sizeof(payload))) {
        ESP_LOGE(TAG, "Failed to encode STATUS ACK");
        return;
    }
    send_packet(context, MTB_MSG_STATUS, payload, sizeof(payload));
}

static uint8_t snapshot_status_flags(const mtb_shared_snapshot_t *snapshot) {
    uint16_t flags = 0u;

    if (snapshot == NULL) {
        return 0u;
    }
    if (snapshot->hardware_estop_active) {
        flags |= MTB_STATUS_ESTOP_ACTIVE;
    }
    if (snapshot->esc_output_active) {
        flags |= MTB_STATUS_ESC_OUTPUT_ACTIVE;
    }
    if (snapshot->sensor_fault) {
        flags |= MTB_STATUS_SENSOR_FAULT;
    }
    if (snapshot->communication_fault) {
        flags |= MTB_STATUS_LINK_TIMEOUT;
    }
    if (!snapshot->hardware_interlock_configured) {
        flags |= MTB_STATUS_HARDWARE_INTERLOCK_UNCONFIGURED;
    }
    if (snapshot->safety_latched) {
        flags |= MTB_STATUS_SAFETY_LATCHED;
    }
    if (snapshot->armed) {
        flags |= MTB_STATUS_ARMED;
    }
    if (snapshot->throttle_lease_expired) {
        flags |= MTB_STATUS_THROTTLE_LEASE_EXPIRED;
    }
    return (uint8_t)(flags & 0xFFu);
}

static bool wait_for_esc_output_off(mtb_shared_state_t *shared) {
    uint32_t elapsed_ms = 0u;
    mtb_shared_snapshot_t snapshot;

    while (elapsed_ms < MTB_STOP_CONFIRM_TIMEOUT_MS) {
        mtb_shared_state_snapshot(shared, &snapshot);
        const uint64_t current_ms = now_ms();
        const bool feedback_fresh = mtb_safety_esc_feedback_is_fresh(
            snapshot.esc_feedback_valid,
            current_ms,
            snapshot.last_esc_feedback_ms,
            MTB_ESC_FEEDBACK_MAX_AGE_MS
        );
        if (
            feedback_fresh
            && !snapshot.esc_output_active
            && snapshot.actual_throttle_permille == 0u
        ) {
            return true;
        }
        vTaskDelay(pdMS_TO_TICKS(MTB_STOP_CONFIRM_POLL_MS));
        elapsed_ms += MTB_STOP_CONFIRM_POLL_MS;
    }

    mtb_shared_state_snapshot(shared, &snapshot);
    const uint64_t current_ms = now_ms();
    return mtb_safety_esc_feedback_is_fresh(
        snapshot.esc_feedback_valid,
        current_ms,
        snapshot.last_esc_feedback_ms,
        MTB_ESC_FEEDBACK_MAX_AGE_MS
    )
        && !snapshot.esc_output_active
        && snapshot.actual_throttle_permille == 0u;
}

static void send_hello_ack(mtb_serial_context_t *context) {
    uint8_t payload[MTB_HELLO_ACK_PAYLOAD_SIZE] = {0};
    uint16_t capabilities = MTB_CAP_TELEMETRY | MTB_CAP_STOP;
#if MTB_ESC_OUTPUT_IMPLEMENTED && MTB_SENSOR_BACKEND_IMPLEMENTED && MTB_HARDWARE_ESTOP_IMPLEMENTED
    capabilities |= MTB_CAP_ARM | MTB_CAP_THROTTLE;
#endif

    if (!mtb_encode_hello_ack_payload(0u, 1u, capabilities, payload, sizeof(payload))) {
        ESP_LOGE(TAG, "Failed to encode HELLO_ACK");
        return;
    }
    send_packet(context, MTB_MSG_HELLO_ACK, payload, sizeof(payload));
}

static void handle_packet(const mtb_packet_t *packet, void *argument) {
    mtb_serial_context_t *context = (mtb_serial_context_t *)argument;
    mtb_shared_snapshot_t snapshot;

    if (packet == NULL || context == NULL) {
        return;
    }

    if (packet->version != MTB_PROTOCOL_VERSION) {
        send_error(context, "Unsupported protocol version");
        return;
    }

    if (packet->message_type == MTB_MSG_HELLO) {
        if (packet->length != 0u) {
            send_error(context, "HELLO payload must be empty");
            return;
        }

        /* HELLO begins a new host session and resets its sequence window. */
        context->host_sequence_valid = false;
        (void)accept_host_sequence(context, packet->sequence);
        context->tx_sequence = 0u;
        mtb_shared_state_on_hello(context->shared, now_ms());
        send_hello_ack(context);
        ESP_LOGI(TAG, "Host handshake completed");
        return;
    }

    mtb_shared_state_snapshot(context->shared, &snapshot);
    if (!snapshot.host_connected) {
        /* No command except HELLO is accepted before a fresh handshake. */
        return;
    }

    if (!accept_host_sequence(context, packet->sequence)) {
        return;
    }

    switch (packet->message_type) {
        case MTB_MSG_HEARTBEAT:
            if (packet->length != 0u) {
                send_error(context, "HEARTBEAT payload must be empty");
                return;
            }
            mtb_shared_state_on_heartbeat(context->shared, now_ms());
            break;

        case MTB_MSG_STOP:
            if (packet->length != 0u) {
                send_error(context, "STOP payload must be empty");
                return;
            }
            mtb_shared_state_request_stop(context->shared);
            {
                const bool output_off = wait_for_esc_output_off(context->shared);
                if (!output_off) {
                    mtb_shared_state_latch_safety_fault(context->shared);
                }
                mtb_shared_state_snapshot(context->shared, &snapshot);
                send_status_ack(
                    context,
                    packet->sequence,
                    output_off
                        ? MTB_COMMAND_RESULT_OK
                        : MTB_COMMAND_RESULT_STOP_TIMEOUT,
                    snapshot_status_flags(&snapshot),
                    snapshot.requested_throttle_permille
                );
                if (output_off) {
                    ESP_LOGW(TAG, "STOP confirmed: ESC output inactive");
                } else {
                    ESP_LOGE(TAG, "STOP timeout: ESC output is still active");
                }
            }
            break;

        case MTB_MSG_ARM: {
            uint32_t nonce = 0u;
            uint8_t result;

            if (!mtb_decode_arm_payload(packet->payload, packet->length, &nonce)) {
                send_error(context, "Invalid ARM payload");
                return;
            }

            result = mtb_shared_state_try_arm(
                context->shared,
                nonce,
                now_ms(),
                CONFIG_MTB_HOST_HEARTBEAT_TIMEOUT_MS,
                MTB_OVERCURRENT_TRIP_MA,
                MTB_OVERTEMPERATURE_TRIP_CENTI_C,
                MTB_ESC_OUTPUT_IMPLEMENTED
                    && MTB_SENSOR_BACKEND_IMPLEMENTED
                    && MTB_HARDWARE_ESTOP_IMPLEMENTED
            );
            mtb_shared_state_snapshot(context->shared, &snapshot);
            send_status_ack(
                context,
                packet->sequence,
                result,
                snapshot_status_flags(&snapshot),
                0u
            );
            if (result == MTB_COMMAND_RESULT_OK) {
                ESP_LOGI(TAG, "ARM accepted; ESC output remains at zero until SET_THROTTLE");
            } else {
                ESP_LOGW(TAG, "ARM rejected with result=%u; output remains inhibited",
                         (unsigned)result);
            }
            break;
        }

        case MTB_MSG_DISARM:
            if (packet->length != 0u) {
                send_error(context, "DISARM payload must be empty");
                return;
            }
            mtb_shared_state_disarm(context->shared);
            {
                const bool output_off = wait_for_esc_output_off(context->shared);
                if (!output_off) {
                    mtb_shared_state_latch_safety_fault(context->shared);
                }
                mtb_shared_state_snapshot(context->shared, &snapshot);
                send_status_ack(
                    context,
                    packet->sequence,
                    output_off
                        ? MTB_COMMAND_RESULT_OK
                        : MTB_COMMAND_RESULT_STOP_TIMEOUT,
                    snapshot_status_flags(&snapshot),
                    snapshot.requested_throttle_permille
                );
                if (output_off) {
                    ESP_LOGI(TAG, "DISARM confirmed: ESC output inactive");
                } else {
                    ESP_LOGE(TAG, "DISARM timeout: ESC output is still active");
                }
            }
            break;

        case MTB_MSG_SET_THROTTLE: {
            mtb_throttle_command_t command;
            if (!mtb_decode_throttle_command(
                    packet->payload, packet->length, &command
                )) {
                send_error(context, "Invalid SET_THROTTLE payload");
                return;
            }

            /*
             * The shared-state API enforces ARM, sensor/interlock checks,
             * monotonic command_id and the throttle lease under one mutex.
             * The current build has no ESC/sensor/E-Stop backends, so a valid
             * command is still rejected as NOT_ARMED or OUTPUT_DISABLED.
             */
            {
                const uint8_t result = mtb_shared_state_apply_throttle_command(
                    context->shared,
                    &command,
                    now_ms(),
                    CONFIG_MTB_HOST_HEARTBEAT_TIMEOUT_MS,
                    MTB_OVERCURRENT_TRIP_MA,
                    MTB_OVERTEMPERATURE_TRIP_CENTI_C,
                    MTB_ESC_OUTPUT_IMPLEMENTED
                        && MTB_SENSOR_BACKEND_IMPLEMENTED
                        && MTB_HARDWARE_ESTOP_IMPLEMENTED
                );
                mtb_shared_state_snapshot(context->shared, &snapshot);
                send_status_ack(
                    context,
                    command.command_id,
                    result,
                    snapshot_status_flags(&snapshot),
                    snapshot.requested_throttle_permille
                );
                if (result != MTB_COMMAND_RESULT_OK) {
                    ESP_LOGW(TAG, "SET_THROTTLE command %u rejected: result=%u",
                             (unsigned)command.command_id, (unsigned)result);
                }
            }
            break;
        }

        default:
            /*
             * TARE, CALIBRATE and test commands are intentionally rejected until
             * hardware pin map, sensors and independent E-Stop are verified.
             * ARM/DISARM have explicit fail-closed handling above.
             */
            send_error(context, "Command disabled by firmware safety policy");
            break;
    }
}

static void send_telemetry(mtb_serial_context_t *context) {
    mtb_shared_snapshot_t snapshot;
    mtb_telemetry_payload_t telemetry = {0};
    uint8_t payload[MTB_TELEMETRY_PAYLOAD_SIZE] = {0};
    uint16_t flags = 0u;

    mtb_shared_state_snapshot(context->shared, &snapshot);

    if (snapshot.hardware_estop_active) {
        flags |= MTB_STATUS_ESTOP_ACTIVE;
    }
    if (snapshot.esc_output_active) {
        flags |= MTB_STATUS_ESC_OUTPUT_ACTIVE;
    }
    if (snapshot.sensor_fault) {
        flags |= MTB_STATUS_SENSOR_FAULT;
    }
    if (snapshot.communication_fault) {
        flags |= MTB_STATUS_LINK_TIMEOUT;
    }
    if (!snapshot.hardware_interlock_configured) {
        flags |= MTB_STATUS_HARDWARE_INTERLOCK_UNCONFIGURED;
    }
    if (snapshot.safety_latched) {
        flags |= MTB_STATUS_SAFETY_LATCHED;
    }
    if (snapshot.armed) {
        flags |= MTB_STATUS_ARMED;
    }
    if (snapshot.throttle_lease_expired) {
        flags |= MTB_STATUS_THROTTLE_LEASE_EXPIRED;
    }

    telemetry.uptime_ms = (uint32_t)now_ms();
    telemetry.status_flags = flags;
    telemetry.commanded_throttle_permille = snapshot.requested_throttle_permille;
    telemetry.actual_throttle_permille = snapshot.actual_throttle_permille;
    telemetry.thrust_mg = snapshot.thrust_mg;
    telemetry.rpm = snapshot.rpm;
    telemetry.bus_mv = snapshot.bus_mv;
    telemetry.current_ma = snapshot.current_ma;
    telemetry.temperature_centi_c = snapshot.temperature_centi_c;
    telemetry.hx711_raw = snapshot.hx711_raw;

    if (!mtb_encode_telemetry_payload(&telemetry, payload, sizeof(payload))) {
        ESP_LOGE(TAG, "Failed to encode telemetry payload");
        return;
    }
    send_packet(context, MTB_MSG_TELEMETRY, payload, sizeof(payload));
}

static esp_err_t configure_uart(void) {
    if (CONFIG_MTB_UART_TX_GPIO < 0 || CONFIG_MTB_UART_RX_GPIO < 0) {
        ESP_LOGE(
            TAG,
            "UART pins are not configured. Set MTB_UART_TX_GPIO and MTB_UART_RX_GPIO in menuconfig."
        );
        return ESP_ERR_INVALID_STATE;
    }
    if (CONFIG_MTB_UART_TX_GPIO == CONFIG_MTB_UART_RX_GPIO) {
        ESP_LOGE(TAG, "UART TX and RX cannot use the same GPIO");
        return ESP_ERR_INVALID_ARG;
    }

    const uart_config_t config = {
        .baud_rate = MTB_UART_BAUDRATE,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };

    esp_err_t error = uart_driver_install(
        MTB_UART_PORT,
        MTB_UART_RX_BUFFER_SIZE,
        MTB_UART_TX_BUFFER_SIZE,
        0,
        NULL,
        0
    );
    if (error != ESP_OK) {
        return error;
    }

    error = uart_param_config(MTB_UART_PORT, &config);
    if (error != ESP_OK) {
        return error;
    }

    return uart_set_pin(
        MTB_UART_PORT,
        CONFIG_MTB_UART_TX_GPIO,
        CONFIG_MTB_UART_RX_GPIO,
        UART_PIN_NO_CHANGE,
        UART_PIN_NO_CHANGE
    );
}

void mtb_task_serial(void *argument) {
    mtb_serial_context_t context = {
        .shared = (mtb_shared_state_t *)argument,
        .tx_sequence = 0u,
        .last_host_sequence = 0u,
        .host_sequence_valid = false,
    };
    mtb_parser_t parser;
    uint8_t rx_buffer[128];
    uint64_t last_telemetry_ms = 0u;

    if (context.shared == NULL) {
        vTaskDelete(NULL);
        return;
    }

    const esp_err_t uart_error = configure_uart();
    if (uart_error != ESP_OK) {
        ESP_LOGE(TAG, "UART task disabled: %s", esp_err_to_name(uart_error));
        vTaskDelete(NULL);
        return;
    }

    mtb_parser_init(&parser);
    ESP_LOGI(TAG, "UART ready: port=%d, baud=%d, 8N1",
             (int)MTB_UART_PORT, MTB_UART_BAUDRATE);

    for (;;) {
        const int received = uart_read_bytes(
            MTB_UART_PORT,
            rx_buffer,
            sizeof(rx_buffer),
            pdMS_TO_TICKS(20)
        );
        if (received > 0) {
            (void)mtb_parser_feed(
                &parser,
                rx_buffer,
                (size_t)received,
                handle_packet,
                &context
            );
        }

        const uint64_t now = now_ms();
        mtb_shared_snapshot_t snapshot;
        mtb_shared_state_snapshot(context.shared, &snapshot);
        if (snapshot.host_connected && now - last_telemetry_ms >= MTB_TELEMETRY_PERIOD_MS) {
            send_telemetry(&context);
            last_telemetry_ms = now;
        }
    }
}
