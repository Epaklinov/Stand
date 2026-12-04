# Motor Test Bench — Windows Desktop

Первая целевая сборка — **Windows x64**, отдельное desktop-приложение на React + TypeScript + Tauri 2. Пользователь получает NSIS-установщик EXE; запускать браузер, Python или Node.js после установки не требуется.

React отвечает за интерфейс оператора. Python/FastAPI работает локально как sidecar, который Tauri запускает и завершает вместе с приложением. CSV/XLSX экспорт использует системный диалог сохранения. Rust забирает данные с loopback API напрямую на диск потоками, без WebView IPC; запись сначала идёт во временный файл, который получает итоговое имя только после полного успешного сохранения.

## Требования для сборки

- Windows 10/11 x64.
- Python 3.11+ x64.
- Node.js LTS с npm.
- Rust stable 1.94+ для x86_64-pc-windows-msvc.
- Visual Studio Build Tools 2022 с workload Desktop development with C++, MSVC и Windows SDK. Сборку запускай из Developer PowerShell for VS 2022, чтобы cl.exe и link.exe были в PATH.
- WebView2 Runtime для запуска dev-приложения. Установщик проверяет его наличие и при необходимости запускает загрузку bootstrapper.

Проверка Rust target:

    rustc --print host-tuple

Ожидаемое значение:

    x86_64-pc-windows-msvc

Установщик собирается через NSIS как EXE. Само приложение и Python sidecar — 64-битные. NSIS bootstrap executable использует Unicode x86-режим для совместимости; это не меняет архитектуру устанавливаемого приложения.

## Подготовка окружения

Открой Developer PowerShell for VS 2022 в корне репозитория. При необходимости разреши активацию venv только для текущего процесса:

    Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -e ".[dev,desktop-build]"

Установи frontend-зависимости:

    cd desktop
    npm install

## Запуск desktop-приложения в режиме разработки

Из папки desktop:

    npm run desktop:dev

Команда генерирует иконки, запускает FastAPI на 127.0.0.1:8765, проверяет, что на порту отвечает именно Motor Test Bench, а затем открывает Tauri desktop-окно с Vite hot reload.

При закрытии окна dev launcher завершает Python backend. При аварийном завершении backend закрывается desktop-процесс.

## Сборка Windows x64 установщика

Из папки desktop:

    npm run desktop:build:windows

PowerShell-скрипт проверяет ОС, 64-битность Python, Node.js, Rust 1.94+, Cargo, cl/link и target triple. Далее он устанавливает PyInstaller extra, генерирует иконки, собирает Python sidecar с параметром --noconsole, явно включает Uvicorn HTTP/WebSocket backends, проверяет PE x64 architecture и запускает Tauri NSIS bundler. Если NSIS не установлен, Tauri CLI может скачать его при первой сборке.

Ожидаемый каталог результата:

    desktop\src-tauri\target\release\bundle\nsis\

Файл установщика имеет суффикс -setup.exe. Установка рассчитана на текущего пользователя и не требует прав администратора. Установщик использует WebView2 download bootstrapper: если WebView2 Runtime уже есть в Windows, повторно загружать его не требуется; если отсутствует, для установки WebView2 понадобится интернет.

Первый установщик пока не подписан сертификатом издателя. При запуске Windows может показать предупреждение SmartScreen или Unknown Publisher. Для публичного распространения позже понадобится code-signing certificate.

Для пересборки после изменения Python, Rust или React-кода повтори команду сборки. Артефакты лежат в desktop/src-tauri/target, desktop/.backend-build и desktop/src-tauri/binaries; они исключены из Git.

## Логи установленного приложения

- Сессии CSV/XLSX: каталог logs внутри пользовательского app data directory приложения.
- Системный лог локального Python backend: logs/backend.log в том же app data directory.
- API и WebSocket слушают только 127.0.0.1:8765.

## Локальные проверки без GitHub Actions

Из корня репозитория:

    python -m pytest -q
    ruff check .

Нативные C-тесты протокола запускаются командами из корневого README.

Из папки desktop:

    npm run build

Проверка frontend TypeScript/Vite не требует сборки установщика. Полная Windows-сборка запускается отдельно:

    npm run desktop:build:windows

Эти команды работают локально и не используют GitHub Actions.

## Ограничения текущей версии

- ESP32-S3 Serial остаётся read-only. Реальные команды газа, тарирования, калибровки и автоматические сценарии заблокированы.
- В firmware skeleton физические датчики, ESC PWM и аппаратный E-Stop backend не активированы.
- Программный STOP не заменяет физический аварийный контур.
- До аппаратной валидации приложение предназначено для симулятора и диагностики, а не для запуска реального двигателя.
