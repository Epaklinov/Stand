# Motor Test Bench

ПО автоматизированного стенда испытания электродвигателей.

> Текущий программный инкремент: desktop-приложение на React + Tauri 2, локальный FastAPI backend, симулятор, read-only USB Serial adapter и ESP-IDF/FreeRTOS firmware skeleton.
> Реальный привод не активируется по умолчанию. Serial-подключение в текущей версии остаётся только для чтения.

## Программная архитектура

- Desktop UI: React + TypeScript + Vite + Recharts.
- Native desktop shell: Tauri 2. Приложение запускается отдельным окном, без обычного браузера.
- Local backend: Python, FastAPI, WebSocket; запускается автоматически локально на 127.0.0.1.
- Device layer: единый интерфейс контроллера, симулятор и read-only USB Serial adapter.
- Test engine: ручной режим, линейный профиль и ступенчатый тест.
- Data processing: электрическая мощность и удельная тяга г/Вт.
- Storage: CSV-логи сессий; XLSX-экспорт со сводкой и исходными отсчётами.
- Protocol: бинарные пакеты с версией, sequence number и CRC-8/ATM.
- Firmware protocol: portable C encoder/parser and HELLO/TELEMETRY payload codec with native host tests.
- ESP32-S3 firmware: ESP-IDF/FreeRTOS skeleton with serial, sensors, ESC and safety tasks.

## Windows x64: запуск desktop-приложения

Первая сборка нацелена на Windows 10/11 x64. Требуются Python 3.11+ x64, Node.js LTS, Rust stable 1.94+ для x86_64-pc-windows-msvc и Visual Studio Build Tools 2022 с workload Desktop development with C++ и Windows SDK. Сборку запускай из Developer PowerShell for VS 2022.

Из корня репозитория в Developer PowerShell for VS 2022:

    Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -e ".[dev,desktop-build]"

Из папки desktop:

    npm install
    npm run desktop:dev

Dev launcher автоматически запускает Python API на 127.0.0.1:8765, проверяет /health и открывает отдельное Tauri desktop-окно. Обычный браузер для работы не нужен.

## Windows x64: сборка установщика

Из папки desktop:

    npm run desktop:build:windows

Команда запускает PowerShell preflight, собирает Python backend через PyInstaller как x64 sidecar без консольного окна и создаёт NSIS setup EXE. Установка рассчитана на текущего пользователя и не требует прав администратора. Если WebView2 Runtime отсутствует, установщику потребуется интернет для его bootstrapper.

Итоговый файл находится в desktop/src-tauri/target/release/bundle/nsis и заканчивается на -setup.exe.

Подробные требования, команды и пути логов: desktop/README.md.

## Основные локальные API

- GET /ports — список доступных COM/Serial-портов.
- POST /connect — подключение симулятора или ESP32-S3 через USB Serial.
- POST /disconnect — закрытие соединения.
- POST /throttle — задание газа в диапазоне 0–100%.
- POST /stop — программная команда остановки.
- POST /tare — тарирование.
- POST /calibrate — задание коэффициента калибровки (в симуляторе).
- POST /test/start — запуск сценария.
- POST /test/abort — прерывание сценария.
- GET /status — текущее состояние.
- GET /files и GET /files/{name} — список и скачивание логов.
- WS /ws — телеметрия и события.

API доступен только на loopback-интерфейсе. Desktop-клиент использует HTTP/WebSocket к локальному процессу; публичный веб-сервер для интерфейса не запускается.

## USB Serial: текущие ограничения

Serial adapter использует 230400 baud, 8N1 и draft protocol v1 из docs/protocol.md. Desktop-клиент умеет перечислять порты, открыть соединение, проверить HELLO/HELLO_ACK и принимать телеметрию. Serial-режим пока только для чтения: throttle, tare, calibration и автоматические сценарии на реальном устройстве заблокированы до согласования payload с прошивкой и аппаратных испытаний. Телеметрия с SENSOR_FAULT отмечается measurements_valid=false: UI не рисует её как измеренные нули, а CSV сохраняет признак валидности. Команда STOP отправляется только если устройство объявило соответствующую capability. Аппаратный E-Stop обязателен независимо от ПК и UART.

Для разработки прошивки и ПК используем единый контракт из docs/protocol.md; изменения payload требуют обновления обеих сторон и локальных тестов.

## Локальные проверки

В main и feat/pc-app-simulator отсутствуют файлы .github/workflows; автоматический GitHub Actions CI не запускается. Проверки выполняются вручную на локальном компьютере из корня:

    python -m pytest -q
    ruff check .

Нативные C-тесты протокола на Windows запускаются из Developer PowerShell for Visual Studio 2022:

    $testDir = Join-Path $env:TEMP "mtb-c-tests"
    New-Item -ItemType Directory -Force $testDir | Out-Null

    cl /nologo /W4 /WX /std:c11 /Ifirmware\protocol /Fe"$testDir\test_protocol.exe" firmware\protocol\mtb_protocol.c firmware\tests\test_protocol.c
    & "$testDir\test_protocol.exe"

    cl /nologo /W4 /WX /std:c11 /Ifirmware\protocol /Fe"$testDir\test_messages.exe" firmware\protocol\mtb_messages.c firmware\tests\test_messages.c
    & "$testDir\test_messages.exe"

    cl /nologo /W4 /WX /std:c11 /Ifirmware\protocol /Fe"$testDir\test_safety_policy.exe" firmware\protocol\mtb_safety_policy.c firmware\tests\test_safety_policy.c
    & "$testDir\test_safety_policy.exe"

На Linux/macOS те же тесты можно собрать совместимым C11 compiler (например, cc); выходные пути адаптируй под свою ОС.
## Ограничения безопасности

Программные STOP/E-STOP — не замена аппаратному аварийному контуру. Первые испытания реального двигателя выполняются только после проверки аппаратной схемы, независимого отключения привода, ограничений тока/температуры/времени и безопасной механической защиты. Текущая версия предназначена для симуляции и не является разрешением на запуск реального двигателя.
