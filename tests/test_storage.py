from pathlib import Path

import pytest

from app.models import Telemetry
from app.services.storage import CsvSessionLogger


def test_csv_logger_creates_file_and_rejects_path_traversal(tmp_path: Path) -> None:
    logger = CsvSessionLogger(tmp_path)
    name = logger.start("unit_test")
    logger.write(Telemetry(connected=True, thrust_g=12.3))
    logger.close()
    assert logger.resolve(name).is_file()
    assert logger.list_files()[0]["name"] == name
    with pytest.raises(ValueError):
        logger.resolve("../secret.csv")
