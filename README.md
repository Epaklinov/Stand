# Motor Test Bench

ПО автоматизированного стенда испытания электродвигателей.

> Текущий инкремент: PC application, read-only USB Serial adapter и ESP-IDF/FreeRTOS firmware skeleton.
> Реальный привод не активируется по умолчанию. До подключения аппаратуры необходимо подтвердить распиновку, параметры ESC, пороги защиты и формат прошивки.

## Состав

- PC application: Python, FastAPI, WebSocket, HTML/CSS/JavaScript, Chart.js.
- Device layer: единый интерфейс контроллера, симулятор и read-only USB Serial adapter.
- Test engine: ручное управление, линейный профиль и ступенчатый тест.
- Data processing: вычисление электрической мощности и удельной тяги г/Вт.
- Storage: CSV-логи сессий; экспорт XLSX.
- Protocol: бинарные пакеты с версией, sequence number и CRC-8/ATM.
- Firmware protocol: portable C encoder/parser and HELLO/TELEMETRY payload codec with native host tests.
- ESP32-S3 firmware: ESP-IDF/FreeRTOS skeleton with serial, sensors, ESC and safety tasks.

## Быстрый запуск

Требуется Python 3.11+.

    python -m venv .venv
    # Windows: .venv\Scripts\activate
    # Linux/macOS: source .venv/bin/activate
    python -m pip install -e ".[dev]"
    python -m uvicorn app.main:app --reload

Откройте http://127.0.0.1:8000. Симулятор включён по умолчанию.

## Основные API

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

## USB Serial: текущие ограничения

Serial adapter использует 230400 baud, 8N1 и draft protocol v1 из `docs/protocol.md`. Веб-интерфейс умеет перечислять порты, открыть соединение, проверить HELLO/HELLO_ACK и принимать телеметрию. Serial-режим пока только для чтения: throttle, tare, calibration и автоматические сценарии на реальном устройстве заблокированы до согласования payload с прошивкой и аппаратных испытаний. Телеметрия с SENSOR_FAULT отмечается `measurements_valid=false`: UI не рисует её как измеренные нули, а CSV сохраняет признак валидности. Команда STOP отправляется только если устройство объявило соответствующую capability. Аппаратный E-Stop обязателен независимо от ПК и UART.

Для разработки прошивки и ПК используем единый контракт из `docs/protocol.md`; изменения payload требуют обновления обеих сторон и тестов.

## Разработка

    python -m pytest -q
    cc -std=c11 -Wall -Wextra -Werror -pedantic -Ifirmware/protocol firmware/protocol/mtb_protocol.c firmware/tests/test_protocol.c -o /tmp/mtb_protocol_test
    /tmp/mtb_protocol_test
    cc -std=c11 -Wall -Wextra -Werror -pedantic -Ifirmware/protocol firmware/protocol/mtb_messages.c firmware/tests/test_messages.c -o /tmp/mtb_messages_test
    /tmp/mtb_messages_test
    cc -std=c11 -Wall -Wextra -Werror -pedantic -Ifirmware/protocol firmware/protocol/mtb_safety_policy.c firmware/tests/test_safety_policy.c -o /tmp/mtb_safety_policy_test
    /tmp/mtb_safety_policy_test
    ruff check .

CI проверяет Python 3.11/3.12, три native C-набора и сборку ESP32-S3 на ESP-IDF 5.5.6. Подробности: docs/architecture.md, docs/protocol.md, docs/hardware-review.md и firmware/esp-idf/README.md.

## Ограничения безопасности

Программные STOP/E-STOP — не замена аппаратному аварийному контуру. Первые испытания реального двигателя выполняются только после проверки аппаратной схемы, независимого отключения привода, ограничений тока/температуры/времени и безопасной механической защиты. Текущая версия предназначена для симуляции и не является разрешением на запуск реального двигателя.
