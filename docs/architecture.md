# Architecture

## Scope of this increment

This branch implements the PC-side application and a simulated controller boundary. The real ESP32-S3 serial transport and firmware are intentionally not implemented yet.

## Runtime components

- **FastAPI** exposes the control API and serves the local operator UI.
- **WebSocket /ws** streams the latest telemetry snapshot at approximately 20 Hz.
- **BenchService** owns connection state, simulated measurements, software interlocks and the test task.
- **CsvSessionLogger** writes samples while an automated test is active.
- **Chart.js UI** visualizes telemetry and sends operator commands.
- **XLSX export** converts a closed CSV session to a workbook.

## Data flow

Browser UI
  | HTTP commands              ^ WebSocket telemetry
  v                            |
FastAPI routes <---------- BenchService
                              |
                     Simulator tick (20 Hz)
                              |
                  CSV logger during test

## Controller interface boundary

The next hardware increment should add a transport adapter (USB UART) implementing the same high-level operations as the simulator:

- connect / disconnect;
- set throttle;
- controlled stop;
- read telemetry;
- tare / calibration commands;
- receive device fault and E-stop state.

A transport adapter must not silently convert missing or stale telemetry into valid measurements. It should report connection health and sample age explicitly.

## Test-engine semantics

- **linear:** ramp the command from 0 to target_percent over duration_s.
- **step:** apply each value in steps for hold_s.
- completion and abort both request throttle 0 and close the CSV file.
- manual throttle is locked while an automated test is running.

## Safety boundary

The current E-stop endpoint is a **software-only latch inside the simulator**. It does not stop or isolate physical power. A real implementation requires an independent hardware stop path and a validated safe state on UART loss, watchdog reset, firmware crash, sensor fault, or PC disconnection.

No current limits, temperature limits, pin assignments, PWM protocol, motor model, or mechanical safe operating envelope are treated as verified by this software increment.
