from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

TELEMETRY_FIELDS = [
    "timestamp",
    "state",
    "commanded_throttle",
    "actual_throttle",
    "voltage_v",
    "current_a",
    "power_w",
    "thrust_g",
    "rpm",
    "temperature_c",
    "specific_thrust_g_per_w",
]


class CsvSessionLogger:
    """Append telemetry samples to one CSV file per test session."""

    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.session_id = uuid4().hex[:8]
        self.path = directory / f"test_{stamp}_{self.session_id}.csv"
        self._file = self.path.open("w", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(self._file, fieldnames=TELEMETRY_FIELDS)
        self._writer.writeheader()
        self._rows_since_flush = 0
        self._closed = False

    def write(self, sample: dict) -> None:
        if self._closed:
            return
        self._writer.writerow({key: sample.get(key) for key in TELEMETRY_FIELDS})
        self._rows_since_flush += 1
        if self._rows_since_flush >= 10:
            self._file.flush()
            self._rows_since_flush = 0

    def close(self) -> None:
        if not self._closed:
            self._file.flush()
            self._file.close()
            self._closed = True

    def __enter__(self) -> CsvSessionLogger:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
