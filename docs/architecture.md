# Архитектура ПО Motor Test Bench — v0.1

## Границы текущего инкремента

В текущей версии реализован программный контур на стороне ПК и синтетический источник телеметрии. Физический USB-UART адаптер и прошивка ESP32-S3 пока не реализованы: распиновка платы, команды ESC, параметры датчиков и окончательные лимиты должны быть подтверждены до интеграции.

## Слои

1. HTTP/WebSocket API (app/main.py) — транспорт интерфейса оператора.
2. Runtime (app/services/runtime.py) — координация устройства, тестового сценария, телеметрии и логирования.
3. Device adapter (app/devices/) — контракт BenchDevice; сейчас доступен SimulatedBench.
4. Safety monitor (app/services/safety.py) — программные проверки тока, температуры, времени теста и свежести команд.
5. Storage (app/services/storage.py) — CSV-сессии, экспорт XLSX.
6. Protocol (app/protocol.py) — независимый пакетный парсер и кодировщик будущего USB-UART транспорта.
7. Frontend (app/templates, app/static) — панель оператора, графики Chart.js, WebSocket клиент.

## Частота и временные параметры

- Целевая частота симуляционной телеметрии: 20 Гц.
- Веб-интерфейс получает поток через WebSocket.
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

`firmware/protocol/mtb_protocol.c` is a portable C implementation of the same packet framing, CRC-8/ATM and incremental parser used by the PC. It deliberately contains no GPIO, sensor, ESC, PWM or E-Stop hardware code. Native compiler tests run in CI so the PC and firmware implementations can be compared before an ESP-IDF transport/task layer is added.
