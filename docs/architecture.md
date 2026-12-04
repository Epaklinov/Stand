# Архитектура ПО Motor Test Bench — v0.1

## Границы текущего инкремента

На стороне ПК реализованы симулятор и read-only USB-UART адаптер. На стороне ESP32-S3 добавлен ESP-IDF/FreeRTOS каркас с четырьмя задачами и общим состоянием. Драйверы физических датчиков, GPIO E-Stop и PWM ESC пока не реализованы: загруженный PCB BOM содержит только разъёмы, LED и резисторы, без MCU и sensor ICs.

## Слои

1. Desktop shell (`desktop/src-tauri`) — Tauri 2: отдельное нативное окно, управление жизненным циклом локального backend, системный диалог сохранения файлов.
2. Desktop UI (`desktop/src`) — React 19 + TypeScript + Vite + Recharts; панель оператора, графики, режимы теста, журнал событий и экспорт.
3. Local API (`app/main.py`) — FastAPI/HTTP и WebSocket. API слушает только `127.0.0.1:8765`; HTML/JS интерфейс с сервера больше не раздаётся.
4. Runtime (`app/services/runtime.py`) — координация устройства, тестового сценария, телеметрии, состояния и логирования.
5. Device adapter (`app/devices/`) — SimulatedBench и read-only SerialBench.
6. Safety monitor (`app/services/safety.py`) — программные проверки тока, температуры, времени теста и свежести команд.
7. Storage (`app/services/storage.py`) — CSV-сессии, экспорт XLSX.
8. Protocol (`app/protocol.py` и `firmware/protocol/`) — пакетный парсер/кодировщик, CRC и общие структуры PC/firmware.
9. Packaged backend (`desktop/scripts/build_backend.py`) — PyInstaller собирает Python sidecar; Tauri запускает его как дочерний процесс и закрывает вместе с окном.

## Частота и временные параметры

- Целевая частота симуляционной телеметрии: 20 Гц.
- React desktop-клиент получает поток через локальный WebSocket; HTTP используется для команд и чтения полного состояния.
- Автоматический тест обновляет команды по профилю; в режиме Step отправляется heartbeat во время выдержки.
- CSV буфер сбрасывается на диск каждые 10 строк и при закрытии файла.

## Сценарии

- Manual: длительная сессия, оператор меняет газ слайдером; остановка закрывает CSV.
- Linear: плавный рост команды газа от 0 до заданной цели за указанное время, затем программная остановка.
- Step: список уровней газа и времени выдержки, затем программная остановка.

## Метрики

- Электрическая мощность: P = U × I.
- Удельная тяга на мощность: thrust_g / power_w, единица г/Вт.
- Показатель г/Вт не следует называть КПД в строгом термодинамическом смысле.

## Будущая интеграция Serial

Serial должен быть отдельной реализацией BenchDevice или транспортным сервисом. Он обязан иметь ограничение времени чтения, повторную синхронизацию по magic bytes, проверку CRC, версию протокола, sequence number, обработку потери связи и подтверждение команд. Настоящая прошивка должна независимо блокировать ESC при watchdog timeout и аппаратном E-Stop.


## USB Serial adapter (read-only)

`app/devices/serial.py` реализует перечисление портов, чтение/запись фреймов, HELLO/HELLO_ACK handshake, decode TELEMETRY и timeout при потере потока. `SerialBench` реализует тот же device contract, что и симулятор, однако `control_enabled=False`: set_throttle, tare, calibration и тестовые профили завершаются отказом. Единственная отправляемая операционная команда — STOP, только если firmware объявила `CAP_STOP`.

Payload v1 является draft контрактом; его нужно сверить с firmware. Serial mode не делает аппаратную интеграцию безопасной и не заменяет физический E-Stop.


## Firmware-side protocol module

`firmware/protocol/mtb_protocol.c` is a portable C implementation of the same packet framing, CRC-8/ATM and incremental parser used by the PC. It deliberately contains no GPIO, sensor, ESC, PWM or E-Stop hardware code. Native compiler tests are run locally (the GitHub Actions workflow is not used in the active branch) so the PC and firmware implementations can be compared before an ESP-IDF transport/task layer is added.


## ESP32-S3 / FreeRTOS skeleton

firmware/esp-idf — ESP-IDF 5.x проект с задачами task_serial, task_sensors, task_esc и task_safety. Состояние совместно используется через mutex. UART работает на 230400 baud 8N1 только после назначения подтверждённых TX/RX GPIO в menuconfig. В конфигурации по умолчанию UART pins = -1 и serial task не запускает порт.

task_serial обрабатывает HELLO, HEARTBEAT, STOP и отправляет 32-байтовую TELEMETRY каждые 50 мс. Потеря heartbeat более 2 секунд сбрасывает уставку в ноль. task_sensors пока публикует нулевые недостоверные значения с SENSOR_FAULT. Аппаратный interlock отмечен как unconfigured. task_esc не инициализирует PWM и держит фактический выход выключенным. Команды SET_THROTTLE/TARE/CALIBRATE отклоняются.

См. docs/hardware-review.md для разбора загруженного PCB.zip и firmware/esp-idf/README.md для сборки.


## Safety policy and native tests

Пороговые условия вынесены в чистую C-функцию firmware/protocol/mtb_safety_policy.c, используемую FreeRTOS-задачей. Она проверяет heartbeat 1.5 с, ток >30 А, температуру >80 °C, наличие sensor fault и конфигурацию аппаратного interlock. Native-тесты проверяют границы и fail-closed поведение без ESP-IDF. Это тестирует программные правила, но не реальное время реакции GPIO/силового отключения.


## ESP32 control-state model

Firmware tracks an explicit `armed` state separately from requested and actual throttle:

- Boot and every new HELLO session start DISARMED.
- ARM requires a non-zero, non-replayed nonce, a connected host with fresh heartbeat, valid sensors, no E-Stop or latched fault, a configured hardware interlock and a ready ESC driver.
- ARM evaluation is performed while holding the shared-state mutex so a concurrently latched fault cannot race an arm transition.
- DISARM and STOP clear `armed`, requested throttle, actual throttle and ESC-active feedback.
- Link timeout, sensor fault, E-Stop, communication fault or safety latch force DISARM and inhibit output.
- TELEMETRY status bit 6 reports ARMED. The operator UI distinguishes SIMULATED mode from the real controller's ARMED/DISARMED state.

The current ESP-IDF build intentionally has `MTB_ESC_OUTPUT_IMPLEMENTED=0`, `MTB_SENSOR_BACKEND_IMPLEMENTED=0` and `MTB_HARDWARE_ESTOP_IMPLEMENTED=0`. It therefore never advertises `CAP_ARM`/`CAP_THROTTLE`; ARM is rejected by the fail-closed checks. SET_THROTTLE is decoded and receives NOT_ARMED or OUTPUT_DISABLED with accepted setpoint 0. No PC-side real Serial control command is enabled.


## Throttle lease watchdog

The draft `SET_THROTTLE` command now carries a bounded 50–250 ms lease. The portable C safety policy checks the active lease deadline and latches a timeout when `now_ms >= lease_deadline_ms`. The shared controller state records the last accepted uint16 command ID, accepts only forward progress (including wraparound), and stores the lease deadline with the requested throttle under its mutex.

Two independent firmware paths check expiry:
- `task_safety` evaluates the lease every safety cycle and latches a fault.
- `task_esc` passes monotonic time into the shared ESC feedback guard, which also disarms and zeros output immediately when the deadline has elapsed.

A lease timeout sets telemetry status bit 7 (`THROTTLE_LEASE_EXPIRED`), disarms the controller and zeros requested/actual throttle. A zero-throttle command does not create an active lease.

The current ESP-IDF build still has no sensor, hardware interlock or ESC output backend. Therefore `SET_THROTTLE` remains rejected and SerialBench remains read-only. The lease policy is implemented and host-tested, but has not been exercised on hardware.


## STOP acknowledgement and ESC feedback

DISARM/STOP clears the requested setpoint and ARMED permission immediately. It does not fabricate an ESC-off feedback value: `actual_throttle_permille` and `esc_output_active` remain at their last reported values until task_esc reports the physical driver's resulting state. The serial task waits up to 500 ms for both feedback values to become zero/off before returning a successful STOP/DISARM ACK. On timeout it returns `STOP_TIMEOUT`, latches a safety fault and leaves the active-output telemetry visible. A new ARM is rejected while ESC output feedback is still active.


ESC feedback is considered usable only after at least one report from `task_esc`. Shared state records `esc_feedback_valid` and monotonic `last_esc_feedback_ms`. ARM is denied until feedback is valid, no older than 100 ms, and confirms zero actual throttle with output inactive. STOP/DISARM waits for the same fresh feedback condition (up to 500 ms); initial zero-initialized RAM values are not accepted as proof of output-off.


## Sensor sample freshness watchdog

The shared state records whether a sensor sample is valid and the monotonic time at which it was published. The sensor task targets a 50 ms cycle; samples older than 150 ms, invalid samples, and timestamps observed after a monotonic-clock regression are treated as sensor faults. The safety task applies this condition continuously, and ARM/SET_THROTTLE admission repeats the same freshness check under the shared-state mutex so a stale sample cannot slip through between safety cycles. Native C tests cover the invalid, clock-regression, boundary and stale cases. This is a software-side guard only; the physical sensor backends remain disabled until wiring and calibration are verified.


## Desktop lifecycle и локальная связь

В режиме разработки `desktop/scripts/dev.mjs` запускает Python API на `127.0.0.1:8765`, проверяет идентичность сервиса через `/health`, затем запускает Vite/Tauri. При завершении desktop-процесса завершается Python backend; если backend аварийно завершается, launcher закрывает desktop окно.

В установленной сборке Tauri запускает PyInstaller sidecar `binaries/mtb-backend`. Данные сессий сохраняются в app data directory пользователя через `MTB_DATA_DIR`, а не рядом с установленным EXE.

CORS и WebSocket Origin ограничены desktop origin и Vite dev origin. Сохранение CSV/XLSX открывает системный диалог; Rust-команда скачивает содержимое с loopback API и пишет его потоково на выбранный путь, без передачи полного массива файла через WebView IPC.

Backend status возвращает `active_test_mode` вместе с `active_test_id`, чтобы React мог восстановить Manual/Linear/Step после переподключения окна. В состоянии `ERROR` обычные команды оператора заблокированы; STOP доступен только при подключённом контроллере и объявленной capability. При неподтверждённом STOP runtime сохраняет последние подтверждённые значения ESC output и не подменяет их нулями.
