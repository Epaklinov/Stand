import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("MTB_DATA_DIR", str(PROJECT_ROOT / "data"))).expanduser()
LOG_DIR = DATA_DIR / "logs"
TELEMETRY_HZ = 20
TELEMETRY_PERIOD_S = 1.0 / TELEMETRY_HZ
MAX_THROTTLE_PERCENT = 100.0
SIMULATOR_ONLY = True
