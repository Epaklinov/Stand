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

- task_serial — UART framing, CRC, HELLO/HELLO_ACK, HEARTBEAT, ARM/DISARM/STOP acknowledgements and 20 Hz telemetry.
- task_sensors — scheduled sensor acquisition placeholder; every sample is timestamped, and a sample older than 150 ms (three 50 ms periods) is treated as invalid by safety, ARM and throttle admission.
- task_esc — output-inhibit task; physical PWM is not implemented.
- task_safety — host heartbeat timeout, throttle command lease, current/temperature thresholds and hardware-interlock guard.

Shared state is protected by a FreeRTOS mutex. The application uses the portable packet codec and payload encoder from firmware/protocol.

## Intentionally unavailable

- ESC PWM output is compiled out. Setting MTB_ESC_OUTPUT_ENABLED to y intentionally fails the build.
- Sensor readings remain zero and are marked invalid.
- The hardware E-Stop input is not configured.
- The HARDWARE_INTERLOCK_UNCONFIGURED telemetry flag remains active.
- ARM is parsed and evaluated by fail-closed safety policy; it is rejected while sensors, hardware interlock or ESC driver are unavailable.
- DISARM and STOP clear ARMED and requested throttle immediately, but retain actual ESC feedback until task_esc confirms PWM/output inactive. STATUS ACK reports OK only after actual throttle is zero and ESC output is inactive; otherwise STOP_TIMEOUT is returned after 500 ms and the fault is latched.
- SET_THROTTLE is parsed and passed through ARM/safety/command-ID/lease admission policy. It is rejected as NOT_ARMED, SAFETY_INHIBIT or OUTPUT_DISABLED in this build and never changes the throttle request.
- A future accepted nonzero throttle command has a 50–250 ms lease. task_safety and the ESC feedback guard independently enforce its deadline; expiry disarms, zeros throttle and latches THROTTLE_LEASE_EXPIRED (telemetry bit 7).
- TARE, CALIBRATE and test commands are rejected.
- No command enables the power stage; software STOP does not switch off physical power.

The uploaded PCB archive is a connector/interface board BOM and does not provide a confirmed ESP32-S3 GPIO map. See docs/hardware-review.md before assigning pins.
