import csv
from datetime import datetime
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from app.services.reports import build_xlsx_report


def test_report_summarizes_only_valid_rows_and_keeps_raw_log(tmp_path: Path) -> None:
    path = tmp_path / "session.csv"
    headers = [
        "timestamp",
        "measurements_valid",
        "thrust_g",
        "rpm",
        "voltage_v",
        "current_a",
        "power_w",
        "temperature_c",
        "efficiency_g_w",
    ]
    rows = [
        {
            "timestamp": "2026-12-02T10:00:00+00:00",
            "measurements_valid": "True",
            "thrust_g": "10",
            "rpm": "1000",
            "voltage_v": "24",
            "current_a": "1",
            "power_w": "24",
            "temperature_c": "30",
            "efficiency_g_w": "0.417",
        },
        {
            "timestamp": "2026-12-02T10:00:01+00:00",
            "measurements_valid": "False",
            "thrust_g": "999",
            "rpm": "9999",
            "voltage_v": "24",
            "current_a": "40",
            "power_w": "960",
            "temperature_c": "90",
            "efficiency_g_w": "1.04",
        },
        {
            "timestamp": "2026-12-02T10:00:02+00:00",
            "measurements_valid": "True",
            "thrust_g": "30",
            "rpm": "2000",
            "voltage_v": "22",
            "current_a": "2",
            "power_w": "44",
            "temperature_c": "40",
            "efficiency_g_w": "0.682",
        },
    ]
    with path.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    workbook = load_workbook(BytesIO(build_xlsx_report(path)), data_only=True)
    assert workbook.sheetnames == ["Summary", "Telemetry"]

    summary = workbook["Summary"]
    values = {
        summary.cell(row, 1).value: summary.cell(row, 2).value
        for row in range(5, summary.max_row)
    }
    assert values["Всего отсчётов"] == 3
    assert values["Достоверных отсчётов"] == 2
    assert values["Недостоверных отсчётов"] == 1
    assert values["Длительность"] == 2
    assert values["Максимальная тяга"] == 30
    assert values["Максимальные обороты"] == 2000
    assert values["Средний ток"] == 1.5

    telemetry = workbook["Telemetry"]
    assert telemetry.max_row == 4
    assert telemetry["C3"].value == 999
    assert isinstance(telemetry["A2"].value, datetime)


def test_legacy_report_without_validity_flag_keeps_samples(tmp_path: Path) -> None:
    path = tmp_path / "legacy.csv"
    with path.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=["timestamp", "thrust_g", "rpm"])
        writer.writeheader()
        writer.writerow({
            "timestamp": "2026-12-02T10:00:00+00:00",
            "thrust_g": "12.5",
            "rpm": "1500",
        })

    workbook = load_workbook(BytesIO(build_xlsx_report(path)), data_only=True)
    summary = workbook["Summary"]
    values = {
        summary.cell(row, 1).value: summary.cell(row, 2).value
        for row in range(5, summary.max_row)
    }
    assert values["Всего отсчётов"] == 1
    assert values["Достоверных отсчётов"] == 1
    assert values["Недостоверных отсчётов"] == 0
