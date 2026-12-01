from __future__ import annotations

import csv
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.models import Telemetry

FIELDS = list(Telemetry.model_fields.keys())


class CsvSessionLogger:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path: Path | None = None
        self._file = None
        self._writer: csv.DictWriter | None = None
        self.samples = 0

    @property
    def active(self) -> bool:
        return self._file is not None

    def start(self, prefix: str = "test") -> str:
        self.close()
        safe_prefix = re.sub(r"[^a-zA-Z0-9_-]", "", prefix) or "test"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = self.directory / f"{safe_prefix}_{stamp}.csv"
        self._file = path.open("w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=FIELDS)
        self._writer.writeheader()
        self.path = path
        self.samples = 0
        return path.name

    def write(self, telemetry: Telemetry) -> None:
        if not self._writer or not self._file:
            return
        self._writer.writerow(telemetry.model_dump(mode="json"))
        self.samples += 1
        if self.samples % 10 == 0:
            self._file.flush()

    def close(self) -> None:
        if self._file:
            self._file.flush()
            self._file.close()
        self._file = None
        self._writer = None

    def list_files(self) -> list[dict[str, Any]]:
        self.directory.mkdir(parents=True, exist_ok=True)
        files = sorted(self.directory.glob("*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
        return [
            {"name": p.name, "size_bytes": p.stat().st_size,
             "modified": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat()}
            for p in files
        ]

    def resolve(self, filename: str) -> Path:
        if Path(filename).name != filename or not filename.endswith(".csv"):
            raise ValueError("Недопустимое имя файла")
        path = (self.directory / filename).resolve()
        if path.parent != self.directory.resolve() or not path.is_file():
            raise FileNotFoundError(filename)
        return path
