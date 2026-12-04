from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import uvicorn


def configure_windowed_logging() -> None:
    # PyInstaller --noconsole sets stdout/stderr to None on Windows.
    # Uvicorn still needs a writable stream for startup and runtime errors.
    if sys.stdout is not None and sys.stderr is not None:
        return

    data_dir = Path(
        os.getenv("MTB_DATA_DIR", str(Path(__file__).resolve().parents[1] / "data"))
    ).expanduser()
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stream = (log_dir / "backend.log").open("a", encoding="utf-8", buffering=1)
    sys.stdout = stream
    sys.stderr = stream


def main() -> None:
    parser = argparse.ArgumentParser(description="Motor Test Bench local API")
    parser.add_argument("--host", default=os.getenv("MTB_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MTB_PORT", "8765")))
    args = parser.parse_args()

    configure_windowed_logging()

    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        log_level=os.getenv("MTB_LOG_LEVEL", "warning"),
        access_log=False,
    )


if __name__ == "__main__":
    main()
