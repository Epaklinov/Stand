# USB-UART protocol draft — v1

Это **предлагаемый контракт** для будущей прошивки ESP32-S3. Он ещё не подтверждён существующей PCB/прошивкой и не должен считаться аппаратно проверенным. До тестов реального привода PC-приложение использует Serial только для чтения; команды газа, тарирования и калибровки заблокированы.

## Параметры линии

- UART: 230400 baud, 8 data bits, no parity, 1 stop bit (8N1).
- Framing: binary.
- Порядок байтов многобайтовых полей: little-endian.
- Максимальная полезная нагрузка: 1024 байта.
- ESP32 отправляет TELEMETRY с целевой частотой 20 Гц.

## Формат пакета

| Поле | Размер | Описание |
|---|---:|---|
| Magic | 2 | `AA 55` |
| Version | 1 | Версия протокола, сейчас 1 |
| Type | 1 | Тип сообщения |
| Sequence | 2 | Счётчик пакета, uint16 LE |
| Length | 2 | Размер payload, uint16 LE |
| Payload | N | Данные |
| CRC | 1 | CRC-8/ATM по полям Version..Payload |

CRC-8/ATM: polynomial `0x07`, init `0x00`, xorout `0x00`, без отражения битов. Парсер обязан переживать неполные чтения, шум перед magic, склеенные пакеты и ошибочную CRC.

## Типы сообщений

| Type | Направление | Назначение | Payload |
|---:|---|---|---|
| `0x01` | ПК → ESP32 | HELLO | пустой |
| `0x02` | ESP32 → ПК | HELLO_ACK | `fw_major:u8, fw_minor:u8, capabilities:u16` |
| `0x03` | ПК → ESP32 | HEARTBEAT | пустой; отправляется каждые 500 мс после handshake |
| `0x10` | ПК → ESP32 | SET_THROTTLE | command_id:u16, throttle_permille:u16, lease_ms:u16 |
| `0x11` | ПК → ESP32 | STOP | пустой; нулевой output и disarm, с ACK |
| `0x12` | ПК → ESP32 | TARE | зарезервирован, пока заблокирован |
| `0x13` | ПК → ESP32 | CALIBRATE | зарезервирован, пока заблокирован |
| `0x14` | ПК → ESP32 | ARM | nonce:u32; требует healthy safety inputs и hardware interlock |
| `0x15` | ПК → ESP32 | DISARM | пустой; сбрасывает armed state и уставку газа, с ACK |
| `0x30` | ESP32 → ПК | TELEMETRY | структура 32 байта ниже |
| `0x31` | ESP32 → ПК | STATUS / ACK | подтверждение command_id, result_code, status_flags и accepted_permille |
| `0x7F` | ESP32 → ПК | ERROR | UTF-8 текст, до 200 байт |

## Управление газом — draft payload contract

Эта секция описывает будущий wire contract и **не включает отправку команд из PC приложения**. Firmware, аппаратные interlock и испытания на реальном приводе ещё отсутствуют.

- `SET_THROTTLE` payload: `command_id:u16, throttle_permille:u16, lease_ms:u16` — little-endian, ровно 6 байт.
- `throttle_permille`: 0..1000 (0..100%).
- `lease_ms`: 50..250 мс. Уставка действует только в пределах lease; при отсутствии обновления ESP32 обязана сбросить output в 0 и защёлкнуть fault.
- ПК должен обновлять команду циклически с периодом не более 50 мс, с монотонно растущим `command_id`. Приёмник принимает только forward delta по модулю 65536; duplicate и старые ID отклоняются как REPLAY.
- Lease начинает действовать при принятии ненулевой уставки. При `now_ms >= lease_deadline_ms` ESP32 снимает ARMED, обнуляет requested/actual throttle, отключает output и защёлкивает safety fault. Нулевая уставка не требует активного throttle lease.
- Lease deadline проверяется и в `task_safety`, и непосредственно в ESC feedback guard, поэтому задержка safety task не продлевает разрешение на output.
- Firmware safety policy всегда запрещает output при host_connected=false, даже до истечения heartbeat timeout.
- `STATUS` ACK payload: `command_id:u16, result_code:u8, status_flags:u8, accepted_permille:u16` — ровно 6 байт.
- Для `SET_THROTTLE` ACK повторяет `command_id` из payload. Для `ARM`, `DISARM` и `STOP` ACK использует outer frame sequence как command_id.
- Result codes: 0 OK, 1 INVALID, 2 NOT_ARMED, 3 SAFETY_INHIBIT, 4 OUTPUT_DISABLED, 5 REPLAY, 6 HOST_DISCONNECTED, 7 ALREADY_ARMED, 8 STOP_TIMEOUT.
- ACK для STOP/DISARM возвращает OK только после свежего ESC feedback (не старше 100 мс), `actual_throttle_permille=0` и `ESC_OUTPUT_ACTIVE=0`. ESP32 ждёт до 500 мс; если свежий feedback не появился или выход остаётся активным, она отправляет STOP_TIMEOUT, защёлкивает fault и сохраняет последнее реальное состояние выхода. ПК не сообщает успешную остановку при STOP_TIMEOUT, ARMED или ESC_OUTPUT_ACTIVE.
- ARM также запрещён, пока хотя бы один свежий feedback от task_esc не подтверждает нулевые обороты/уставку и выключенный выход. Нулевые значения после старта RAM не считаются feedback.
- `ARM` payload: ненулевой `nonce:u32` little-endian. Host генерирует новый nonce для каждой ARM-попытки. Контроллер принимает его однократно в пределах текущей сессии MCU; повтор nonce возвращает REPLAY. Nonce — защита от случайного повтора, не механизм аутентификации.
- ARM разрешается только при подключённом host, свежем heartbeat, исправных датчиках, отсутствии E-Stop/fault, настроенном hardware interlock и готовом драйвере ESC. После ARM выход остаётся 0 до отдельной SET_THROTTLE.
- `DISARM` payload пустой. Команды DISARM и STOP обнуляют requested/actual throttle, отключают output и снимают armed state. STOP — приоритетная команда остановки.
- Любой heartbeat timeout, sensor fault, E-Stop, communication fault или safety latch автоматически снимает armed state.
- ESP32 обязана ограничивать ramp-rate и проверять ток/температуру локально; ПК не является единственным safety layer.

Golden vector для SET_THROTTLE: command_id=0x1234, target=750 permille, lease=250 ms → bytes `34 12 EE 02 FA 00`.

## HELLO_ACK capabilities

`capabilities` — битовая маска uint16:

- bit 0 `CAP_TELEMETRY` — устройство передаёт TELEMETRY;
- bit 1 `CAP_STOP` — устройство реализует команду STOP;
- bit 2 `CAP_THROTTLE` — резерв под управление приводом;
- bit 3 `CAP_TARE` — резерв под тарирование;
- bit 4 `CAP_CALIBRATE` — резерв под калибровку;
- bit 5 `CAP_ARM` — контроллер способен безопасно выполнить ARM при подтверждённой реализации драйверов и аппаратных interlock.

PC не разблокирует управление приводом только по capability-флагу. Для этого нужны согласованный payload, отдельная конфигурация разрешения и успешная проверка safety-контуров.

## TELEMETRY payload — ровно 32 байта

Формат `struct` в Python: `<IHHHiIIIhi` (little-endian).

| Поле | Тип | Единицы / масштаб |
|---|---|---|
| `uptime_ms` | uint32 | миллисекунды с запуска MCU |
| `status_flags` | uint16 | битовая маска состояния |
| `commanded_throttle` | uint16 | промилле от полного диапазона: 0..1000 = 0..100% |
| `actual_throttle` | uint16 | промилле от полного диапазона: 0..1000 = 0..100% |
| `thrust_mg` | int32 | миллиграммы силы, перевод в граммы делением на 1000 |
| `rpm` | uint32 | об/мин |
| `bus_mv` | uint32 | милливольты, перевод в В делением на 1000 |
| `current_ma` | uint32 | миллиамперы, перевод в А делением на 1000 |
| `temperature_centi_c` | int16 | сотые доли °C, перевод делением на 100 |
| `hx711_raw` | int32 | необработанный signed ADC count |

`status_flags`:

- bit 0 — аппаратный E-Stop активен;
- bit 1 — ESC PWM/output активен по feedback задачи ESC; этот бит не сбрасывается только из-за получения STOP, а обновляется после подтверждения драйвера;
- bit 2 — ошибка одного или нескольких датчиков;
- bit 3 — истёк watchdog heartbeat связи с ПК;
- bit 4 — аппаратная блокировка/E-Stop ещё не сконфигурирована;
- bit 5 — защёлкнута программная аварийная защита (например, превышен ток или температура);
- bit 6 — контроллер находится в состоянии ARMED (это разрешение на управление, не признак активного PWM);
- bit 7 — истёк lease последней ненулевой команды газа; ошибка защёлкнута до отдельной процедуры восстановления.

`power_w` вычисляется на ПК как `voltage_v × current_a`; `efficiency_g_w` — отношение измеренной тяги в граммах к электрической мощности в ваттах. Это удельная тяга на мощность, не КПД в строгом физическом смысле.

## Sequence и повторное подключение

- Счётчик uint16 увеличивается независимо в каждом направлении и переполняется по модулю 65536.
- Получатель принимает только последовательное движение вперёд; пропуски допускаются, потому что телеметрия может быть потеряна.
- Повторные и запоздавшие пакеты игнорируются.
- HELLO_ACK начинает новую сессию MCU и сбрасывает окно приёма на ПК.
- Если uptime_ms в TELEMETRY стал меньше предыдущего значения, ПК считает, что MCU перезапустился (или переполнился uint32 uptime), и начинает новое окно sequence.

## Поведение соединения

1. PC открывает порт, отправляет HELLO и ждёт HELLO_ACK до 2 секунд.
2. После HELLO_ACK ждёт первый валидный TELEMETRY до 2 секунд.
3. После handshake ПК передаёт HEARTBEAT каждые 500 мс. Отсутствие heartbeat более 1.5 секунды защёлкивает software safety fault и обнуляет уставку.
4. При токе выше 30 А или температуре выше 80 °C прошивка защёлкивает software safety fault. Эти пороги взяты из исходной структурной схемы; калибровка датчиков пока не реализована.
5. Внутренний task watchdog safety-задачи настроен на 3 секунды.
6. После успешного рукопожатия PC может отправить STOP только при `CAP_STOP`.
7. Если TELEMETRY отсутствует более 1.5 секунды, соединение помечается как ERROR.
8. Firmware разбирает ARM, DISARM, STOP и SET_THROTTLE. ARM проходит fail-closed safety policy; DISARM/STOP сбрасывают armed state.
9. SET_THROTTLE проходит общую policy: проверка ARMED, safety inputs, готовности драйвера, command_id и диапазона lease. В текущей сборке драйвер не готов, поэтому команда отклоняется как NOT_ARMED/SAFETY_INHIBIT/OUTPUT_DISABLED и не меняет уставку.
10. Если ненулевая уставка когда-либо будет принята в сборке с проверенным драйвером, истечение lease снимает ARMED, обнуляет уставку и включает bit 7 THROTTLE_LEASE_EXPIRED.
11. В текущей сборке capabilities ARM/THROTTLE не объявляются: датчики, hardware interlock и ESC driver не реализованы. ARM гарантированно отклоняется. PC SerialBench остаётся read-only и не отправляет эти команды.
12. Численный предел максимального времени испытания в исходной схеме не указан; firmware TEST_START пока не реализован.
13. Аппаратный аварийный контур должен отключать привод независимо от ESP32 task scheduling, UART и ПК.

Любое изменение формата требует синхронного изменения firmware и PC, обновления документа и golden-тестов на обеих сторонах.
