# ESP32-S3 / ESP-IDF firmware skeleton

This is the FreeRTOS application skeleton for the Motor Test Bench.

## Target and build

Use ESP-IDF 5.x with an ESP32-S3 target:

    cd firmware/esp-idf
    idf.py set-target esp32s3
    idf.py menuconfig
    idf.py build

Before using UART, set Motor Test Bench → USB-UART TX GPIO and USB-UART RX GPIO to the verified pins for the actual module/carrier board. Both are -1 by default; with that default the serial task exits without configuring a UART.

Flash/monitor only after the actual power and USB/UART wiring has been checked:

    idf.py flash monitor

## Tasks

- task_serial — UART framing, CRC, HELLO/HELLO_ACK, HEARTBEAT, STOP and 20 Hz telemetry.
- task_sensors — scheduled sensor acquisition placeholder.
- task_esc — output-inhibit task; physical PWM is not implemented.
- task_safety — host heartbeat timeout and hardware-interlock guard.

Shared state is protected by a FreeRTOS mutex. The application uses the portable packet codec and payload encoder from firmware/protocol.

## Intentionally unavailable

- ESC PWM output is compiled out. Setting MTB_ESC_OUTPUT_ENABLED to y intentionally fails the build.
- Sensor readings remain zero and are marked invalid.
- The hardware E-Stop input is not configured.
- The HARDWARE_INTERLOCK_UNCONFIGURED telemetry flag remains active.
- SET_THROTTLE, TARE and CALIBRATE commands are rejected.
- The only accepted control command is software STOP; it does not switch off the power stage.

The uploaded PCB archive is a connector/interface board BOM and does not provide a confirmed ESP32-S3 GPIO map. See docs/hardware-review.md before assigning pins.
