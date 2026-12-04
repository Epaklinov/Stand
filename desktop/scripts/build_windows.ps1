$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$desktopDir = Resolve-Path (Join-Path $scriptDir "..")
$repoRoot = Resolve-Path (Join-Path $desktopDir "..")
$expectedTarget = "x86_64-pc-windows-msvc"

function Require-Command([string]$Name, [string]$InstallHint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "$Name не найден. $InstallHint"
    }
}

Write-Host "Motor Test Bench — Windows x64 build" -ForegroundColor Cyan

if ($env:OS -ne "Windows_NT") {
    throw "Сборка этого установщика должна выполняться в Windows PowerShell."
}

Require-Command "python" "Установи Python 3.11+ и добавь его в PATH."
Require-Command "node" "Установи Node.js LTS."
Require-Command "npm" "Переустанови Node.js LTS с npm."
Require-Command "rustc" "Установи Rust через rustup с MSVC toolchain."
Require-Command "cargo" "Установи Rust через rustup с MSVC toolchain."
Require-Command "cl" "Открой Developer PowerShell for Visual Studio 2022 с MSVC C++ Build Tools."
Require-Command "link" "Открой Developer PowerShell for Visual Studio 2022 с MSVC linker в PATH."

$rustVersionOutput = & rustc --version
if ($LASTEXITCODE -ne 0) {
    throw "Не удалось определить версию Rust."
}
$rustVersionText = $rustVersionOutput -join " "
$rustVersion = ($rustVersionText -replace '^rustc\s+', '') -replace '\s+.*$', ''
$rustParts = $rustVersion -split '\.'
if ($rustParts.Count -lt 2) {
    throw "Не удалось разобрать версию Rust: $rustVersion"
}
if ([int]$rustParts[0] -lt 1 -or ([int]$rustParts[0] -eq 1 -and [int]$rustParts[1] -lt 94)) {
    throw "Нужен Rust 1.94 или новее, найден Rust $rustVersion."
}

$targetOutput = & rustc --print host-tuple
if ($LASTEXITCODE -ne 0) {
    throw "Не удалось определить Rust target triple."
}
$target = ($targetOutput -join "").Trim()
if ($target -ne $expectedTarget) {
    throw "Ожидается Rust target $expectedTarget, обнаружен '$target'. Установи x64 MSVC toolchain."
}

$pythonOutput = & python -c "import struct,sys; print('%d.%d|%d' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P') * 8))"
if ($LASTEXITCODE -ne 0) {
    throw "Не удалось запустить Python."
}
$pythonInfo = ($pythonOutput -join "").Trim()
$pythonParts = $pythonInfo -split '\|'
if ($pythonParts.Count -ne 2) {
    throw "Не удалось разобрать версию и разрядность Python: $pythonInfo"
}
$pythonVersion = $pythonParts[0]
$pythonBits = [int]$pythonParts[1]
if ($pythonBits -ne 64) {
    throw "Нужен 64-битный Python, найден $pythonBits-bit Python $pythonVersion."
}
$pythonVersionParts = $pythonVersion -split '\.'
if ($pythonVersionParts.Count -lt 2 -or [int]$pythonVersionParts[0] -ne 3 -or [int]$pythonVersionParts[1] -lt 11) {
    throw "Нужен Python 3.11 или новее, найден Python $pythonVersion."
}

Write-Host "Python: $pythonVersion x64"
Write-Host "Rust: $rustVersion"
Write-Host "Rust target: $target"

Push-Location $repoRoot
try {
    & python -m pip install -e ".[desktop-build]"
    if ($LASTEXITCODE -ne 0) {
        throw "Не удалось установить Python desktop-build зависимости."
    }

    Push-Location $desktopDir
    try {
        & npm install
        if ($LASTEXITCODE -ne 0) {
            throw "npm install завершился с ошибкой."
        }

        & npm run desktop:build
        if ($LASTEXITCODE -ne 0) {
            throw "Сборка Tauri/NSIS завершилась с ошибкой."
        }
    }
    finally {
        Pop-Location
    }
}
finally {
    Pop-Location
}

$installerDir = Join-Path $desktopDir "src-tauri\target\release\bundle\nsis"
Write-Host ""
Write-Host "Сборка завершена. Поиск установщика:" -ForegroundColor Green
Write-Host $installerDir
$installers = @(Get-ChildItem -Path $installerDir -Filter "*-setup.exe" -File -ErrorAction SilentlyContinue)
if ($installers.Count -eq 0) {
    throw "Tauri завершился без NSIS setup EXE. Проверь вывод предыдущих шагов сборки."
}
$installers | Select-Object FullName, Length, LastWriteTime
