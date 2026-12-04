from __future__ import annotations

import argparse
import os

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Motor Test Bench local API")
    parser.add_argument("--host", default=os.getenv("MTB_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MTB_PORT", "8765")))
    args = parser.parse_args()

    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        log_level=os.getenv("MTB_LOG_LEVEL", "warning"),
        access_log=False,
    )


if __name__ == "__main__":
    main()
