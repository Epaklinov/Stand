# Firmware-side protocol library

This folder contains the portable C protocol codec/parser shared with the ESP32-S3 firmware.

- firmware/protocol/mtb_protocol.h — packet structures and API.
- firmware/protocol/mtb_protocol.c — CRC-8/ATM, encoder and incremental parser.
- firmware/tests/test_protocol.c — host-side packet framing tests.
- firmware/tests/test_messages.c — host-side HELLO_ACK/TELEMETRY payload codec tests.
- firmware/protocol/mtb_safety_policy.c — portable safety decision rules.
- firmware/tests/test_safety_policy.c — host-side boundary tests for ESC feedback freshness, heartbeat, throttle lease expiry, command-ID replay, current, temperature, sensor fault, interlock and ARM eligibility.

The protocol/message/safety-policy modules are independent of ESP-IDF, GPIO assignments and motor hardware. They define and validate wire payloads and arm eligibility, but do not configure PWM, sensors, ESC or an emergency-stop circuit. Those items must be added only after the hardware revision is confirmed.

## Run host tests

From the repository root:

    cc -std=c11 -Wall -Wextra -Werror -pedantic \
      -Ifirmware/protocol \
      firmware/protocol/mtb_protocol.c firmware/tests/test_protocol.c \
      -o /tmp/mtb_protocol_test
    /tmp/mtb_protocol_test
    cc -std=c11 -Wall -Wextra -Werror -pedantic -Ifirmware/protocol firmware/protocol/mtb_messages.c firmware/tests/test_messages.c -o /tmp/mtb_messages_test
    /tmp/mtb_messages_test
    cc -std=c11 -Wall -Wextra -Werror -pedantic -Ifirmware/protocol firmware/protocol/mtb_safety_policy.c firmware/tests/test_safety_policy.c -o /tmp/mtb_safety_policy_test
    /tmp/mtb_safety_policy_test

Protocol source of truth: docs/protocol.md.


## ESP32-S3 application

The ESP-IDF project skeleton lives in firmware/esp-idf. It contains the four FreeRTOS tasks, mutex-protected shared state, UART protocol handling, heartbeat watchdog and safe output-inhibit behavior. See firmware/esp-idf/README.md.

The current BOM from the uploaded PCB archive contains connectors/passives only. GPIO mapping, sensor drivers, hardware E-Stop and ESC PWM remain unconfigured. Do not connect a motor expecting this skeleton to control it.
