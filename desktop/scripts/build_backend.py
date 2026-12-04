from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from pathlib import Path


DESKTOP_DIR = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = DESKTOP_DIR.parent
TAURI_BINARIES = DESKTOP_DIR / "src-tauri" / "binaries"
BUILD_DIR = DESKTOP_DIR / ".backend-build"
DIST_DIR = BUILD_DIR / "dist"


def rust_target_triple() -> str:
    result = subprocess.run(
        ["rustc", "-vV"],
        check=True,
        capture_output=True,
        text=True,
    )
    for line in result.stdout.splitlines():
        if line.startswith("host: "):
            return line.removeprefix("host: ").strip()
    raise RuntimeError("Не удалось определить target triple из rustc -vV")


def build() -> Path:
    target = rust_target_triple()
    executable_suffix = ".exe" if platform.system() == "Windows" else ""
    output_name = "mtb-backend-" + target + executable_suffix

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "mtb-backend",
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
        "serial.tools",
        "--collect-all",
        "uvicorn",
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

    built_executable = DIST_DIR / ("mtb-backend" + executable_suffix)
    if not built_executable.is_file():
        raise FileNotFoundError("PyInstaller не создал backend: " + str(built_executable))

    TAURI_BINARIES.mkdir(parents=True, exist_ok=True)
    target_executable = TAURI_BINARIES / output_name
    shutil.copy2(built_executable, target_executable)
    print("Tauri sidecar готов: " + str(target_executable))
    return target_executable


if __name__ == "__main__":
    try:
        build()
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from error
