from __future__ import annotations

import platform
import shutil
import struct
import subprocess
import sys
from pathlib import Path


DESKTOP_DIR = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = DESKTOP_DIR.parent
TAURI_BINARIES = DESKTOP_DIR / "src-tauri" / "binaries"
TAURI_ICONS = DESKTOP_DIR / "src-tauri" / "icons"
BUILD_DIR = DESKTOP_DIR / ".backend-build"
DIST_DIR = BUILD_DIR / "dist"
WINDOWS_X64_TRIPLE = "x86_64-pc-windows-msvc"


def rust_target_triple() -> str:
    result = subprocess.run(
        ["rustc", "--print", "host-tuple"],
        check=True,
        capture_output=True,
        text=True,
    )
    target = result.stdout.strip()
    if not target:
        raise RuntimeError("rustc не вернул host target triple")
    return target


def verify_windows_x64_environment() -> str:
    if platform.system() != "Windows":
        raise RuntimeError(
            "Первый установщик собирается только на Windows x64. "
            "Открой PowerShell на целевом Windows-компьютере."
        )

    if shutil.which("rustc") is None:
        raise RuntimeError("rustc не найден. Установи Rust MSVC toolchain.")
    if shutil.which("cargo") is None:
        raise RuntimeError("Cargo не найден. Установи Rust MSVC toolchain.")

    target = rust_target_triple()
    if target != WINDOWS_X64_TRIPLE:
        raise RuntimeError(
            f"Нужен Rust target {WINDOWS_X64_TRIPLE}, обнаружен {target}"
        )

    return target


def verify_pe_x64(executable: Path) -> None:
    with executable.open("rb") as stream:
        if stream.read(2) != b"MZ":
            raise RuntimeError(f"Файл не является Windows PE executable: {executable}")
        stream.seek(0x3C)
        header_offset = struct.unpack("<I", stream.read(4))[0]
        stream.seek(header_offset)
        if stream.read(4) != b"PE\0\0":
            raise RuntimeError(f"Некорректный PE header: {executable}")
        machine = struct.unpack("<H", stream.read(2))[0]

    if machine != 0x8664:
        raise RuntimeError(
            f"Sidecar должен быть x64 (PE machine 0x8664), обнаружен 0x{machine:04x}"
        )


def build() -> Path:
    target = verify_windows_x64_environment()
    output_name = f"mtb-backend-{target}.exe"

    icon_file = TAURI_ICONS / "icon.ico"
    if not icon_file.is_file():
        raise FileNotFoundError(
            f"Не найдена иконка {icon_file}. Сначала выполни npm run desktop:icons."
        )

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--noconsole",
        "--name",
        "mtb-backend",
        "--icon",
        str(icon_file),
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR / "work"),
        "--specpath",
        str(BUILD_DIR),
        "--paths",
        str(REPOSITORY_ROOT),
        "--collect-submodules",
        "app",
        "--collect-submodules",
        "serial",
        "--collect-all",
        "uvicorn",
        "--collect-all",
        "websockets",
        "--collect-all",
        "wsproto",
        "--collect-all",
        "httptools",
        "--collect-all",
        "fastapi",
        "--collect-all",
        "pydantic",
        "--collect-all",
        "openpyxl",
        "--hidden-import",
        "app.main",
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        str(REPOSITORY_ROOT / "app" / "launcher.py"),
    ]

    subprocess.run(command, cwd=REPOSITORY_ROOT, check=True)

    built_executable = DIST_DIR / "mtb-backend.exe"
    if not built_executable.is_file():
        raise FileNotFoundError(
            f"PyInstaller не создал backend: {built_executable}"
        )
    verify_pe_x64(built_executable)

    TAURI_BINARIES.mkdir(parents=True, exist_ok=True)
    target_executable = TAURI_BINARIES / output_name
    shutil.copy2(built_executable, target_executable)
    verify_pe_x64(target_executable)
    print(f"Tauri Windows x64 sidecar готов: {target_executable}")
    return target_executable


if __name__ == "__main__":
    try:
        build()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from error
