# UART protocol draft

Status: **draft for software integration only**. This document and the Python codec do not establish that the current PCB or ESC uses these settings. Firmware implementation must be reviewed together with the actual board revision.

## Physical link

- Transport: USB-UART
- Initial baud rate: 230400
- Framing: 8 data bits, no parity, 1 stop bit (8N1)
- Binary frames; no line delimiters
- Maximum payload: 512 bytes

## Frame

All multi-byte integers are little-endian.

| Field | Size | Description |
|---|---:|---|
| Sync | 2 | AA 55 |
| Version | 1 | Protocol version, currently 1 |
| Type | 1 | Message type |
| Sequence | 2 | uint16, wraps modulo 65536 |
| Payload length | 2 | uint16, 0–512 |
| Payload | N | Message-specific data |
| CRC-8 | 1 | CRC over Version through Payload |

CRC parameters: polynomial 0x07, initial value 0x00, non-reflected input/output, xor-out 0x00.

## Proposed message types

| Type | Name | Direction |
|---:|---|---|
| 0x01 | HELLO | PC → MCU |
| 0x02 | HELLO_ACK | MCU → PC |
| 0x10 | SET_THROTTLE | PC → MCU |
| 0x11 | STOP | PC → MCU |
| 0x12 | TARE | PC → MCU |
| 0x13 | CALIBRATE | PC → MCU |
| 0x20 | TELEMETRY | MCU → PC |
| 0x21 | STATUS | MCU → PC |
| 0x30 | TEST_START | PC → MCU |
| 0x31 | TEST_ABORT | PC → MCU |
| 0x7F | ERROR | Either direction |

Payload layouts, units, scaling, command acknowledgements and firmware timing are not frozen yet. They must be specified before enabling a real serial driver.

## Parser requirements

- accept partial UART reads and multiple concatenated frames;
- validate sync, version, declared length and CRC;
- discard malformed input and resynchronize;
- bound memory use to avoid unbounded growth on a noisy link;
- track sequence numbers and stale telemetry;
- never interpret a missing response as a successful command.
