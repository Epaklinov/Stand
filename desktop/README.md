# Motor Test Bench — Desktop

Desktop-клиент проекта построен на React + TypeScript + Tauri 2. Он запускается отдельным приложением Windows/macOS/Linux и не требует открытия браузера. CSV/XLSX экспорт открывает системный диалог сохранения и передаёт данные потоково от локального API прямо на диск, не перенося весь файл через WebView IPC.

React отвечает за интерфейс оператора. Python/FastAPI остаётся локальным backend: симулятор, USB Serial read-only, сценарии, телеметрия и журналирование. В установленном приложении Python backend упаковывается в sidecar через PyInstaller и запускается из Tauri.

## Разработка

Требуется Python 3.11+, Node.js LTS и Rust 1.94+ toolchain (native dialog plugin использует актуальный Tauri dialog plugin).

Системные зависимости Tauri:
- Windows: Microsoft C++ Build Tools с workload Desktop development with C++, Microsoft Edge WebView2 Runtime и Rust MSVC toolchain
- macOS: Xcode Command Line Tools и Rust
- Linux: WebKitGTK 4.1 development packages, GTK/build tools и системные библиотеки для выбранного дистрибутива

Полный актуальный список системных зависимостей приведён в официальной инструкции Tauri: https://v2.tauri.app/start/prerequisites/.

Из корня репозитория:

    python -m venv .venv

Активировать окружение:
- Windows: .venv/Scripts/activate
- Linux/macOS: source .venv/bin/activate

Установить backend:

    python -m pip install -e ".[dev]"

Установить frontend:

    cd desktop
    npm install

Запустить desktop-приложение:

    npm run desktop:dev

Скрипт запускает FastAPI на 127.0.0.1:8765, ждёт /health, затем запускает Tauri и Vite. При закрытии desktop-процесса dev-скрипт завершает Python backend.

## Сборка установщика

Из корня репозитория установить зависимости backend для сборки:

    python -m pip install -e ".[desktop-build]"

Затем из desktop:

    npm run desktop:build

Скрипт сначала генерирует иконки из app-icon.svg, затем собирает Python backend через PyInstaller и размещает платформенный sidecar в src-tauri/binaries. После этого запускается Tauri bundler.

Для другой целевой ОС sidecar нужно собирать на соответствующей ОС/target toolchain. Сам установщик не требует отдельной установки Python или Node.js. Если на Windows сборка MSI не нужна или недоступна, можно собрать NSIS-пакет командой Tauri с параметром --bundles nsis.

## Архитектура соединения

- React использует только http://127.0.0.1:8765 и ws://127.0.0.1:8765.
- FastAPI слушает только loopback-интерфейс, а CORS/WebSocket Origin ограничены desktop origin и Vite dev origin.
- Логи испытаний хранятся в MTB_DATA_DIR; в development это data/logs репозитория, в установленной сборке — app data directory пользователя.
- В текущем контракте ESP32-S3 остаётся read-only. UI не отправляет на реальный контроллер команды газа, тарирования или калибровки.
- Backend status содержит active_test_mode, поэтому после переподключения React восстанавливает правильную блокировку ручного газа для Manual/Linear/Step.
- При неподтверждённом STOP backend сохраняет последние подтверждённые actual_throttle/ARM/ESC значения и не подменяет их нулями.

## Проверки без GitHub Actions

Чтобы не расходовать GitHub Actions minutes, workflow CI в этой ветке отключён удалением .github/workflows/ci.yml. Проверки выполняются локально.

Из корня репозитория:

    python -m pytest -q
    ruff check .

Нативные C-тесты протокола запускаются командами из корневого README.

Проверка React/TypeScript без упаковки приложения, из папки desktop:

    npm install
    npm run build

Полная локальная сборка Tauri/PyInstaller:

    npm run desktop:build

Эти команды запускаются на твоём компьютере и не используют GitHub Actions.
