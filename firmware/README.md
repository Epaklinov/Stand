# Firmware-side protocol library

This folder contains the portable C protocol codec/parser shared with the ESP32-S3 firmware.

- firmware/protocol/mtb_protocol.h — packet structures and API.
- firmware/protocol/mtb_protocol.c — CRC-8/ATM, encoder and incremental parser.
- firmware/tests/test_protocol.c — host-side tests, compiled with the system C compiler.

The module is independent of ESP-IDF, GPIO assignments and motor hardware. It does not configure PWM, sensors, ESC or an emergency-stop circuit. Those items must be added in the ESP-IDF application only after the hardware revision is confirmed.

## Run host tests

From the repository root:

    cc -std=c11 -Wall -Wextra -Werror -pedantic \
      -Ifirmware/protocol \
      firmware/protocol/mtb_protocol.c firmware/tests/test_protocol.c \
      -o /tmp/mtb_protocol_test
    /tmp/mtb_protocol_test

Protocol source of truth: docs/protocol.md.
