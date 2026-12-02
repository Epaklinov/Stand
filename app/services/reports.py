from __future__ import annotations

import csv
import io
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

BOOLEAN_FIELDS = {
    "connected",
    "emergency_stop",
    "armed",
    "esc_output_active",
    "control_enabled",
    "stop_enabled",
    "measurements_valid",
}
NUMERIC_FIELDS = {
    "commanded_throttle",
    "actual_throttle",
    "thrust_g",
    "rpm",
    "voltage_v",
    "current_a",
    "power_w",
    "temperature_c",
    "efficiency_g_w",
    "hx711_raw",
}
METRICS = (
    ("Максимальная тяга", "thrust_g", "г", "max"),
    ("Средняя тяга", "thrust_g", "г", "mean"),
    ("Максимальные обороты", "rpm", "об/мин", "max"),
    ("Средние обороты", "rpm", "об/мин", "mean"),
    ("Максимальный ток", "current_a", "А", "max"),
    ("Средний ток", "current_a", "А", "mean"),
    ("Максимальное напряжение", "voltage_v", "В", "max"),
    ("Среднее напряжение", "voltage_v", "В", "mean"),
    ("Максимальная мощность", "power_w", "Вт", "max"),
    ("Средняя мощность", "power_w", "Вт", "mean"),
    ("Максимальная температура", "temperature_c", "°C", "max"),
    ("Максимальная удельная тяга", "efficiency_g_w", "г/Вт", "max"),
)


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def _number(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        numeric = float(value)
    except ValueError:
        return None
    return numeric if math.isfinite(numeric) else None


def _excel_value(field: str, value: str | None) -> Any:
    if value is None or value == "":
        return None
    if field in BOOLEAN_FIELDS:
        return value.strip().lower() in {"true", "1", "yes"}
    if field == "timestamp":
        return _parse_timestamp(value) or value
    if field in NUMERIC_FIELDS:
        numeric = _number(value)
        if numeric is None:
            return value
        return int(numeric) if field == "hx711_raw" else numeric
    return value


def _is_valid_measurement(row: dict[str, str], has_validity_flag: bool) -> bool:
    if not has_validity_flag:
        # Legacy CSV files predate the validity flag and contain simulator samples.
        return True
    return row.get("measurements_valid", "").strip().lower() in {"true", "1", "yes"}


def _metric_value(rows: list[dict[str, str]], field: str, operation: str) -> float | None:
    values = [
        value
        for row in rows
        if (value := _number(row.get(field))) is not None
    ]
    if not values:
        return None
    if operation == "max":
        return round(max(values), 3)
    return round(sum(values) / len(values), 3)


def build_xlsx_report(csv_path: Path) -> bytes:
    """Create a workbook with a session summary and the complete raw telemetry log."""
    with csv_path.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        headers = list(reader.fieldnames or [])
        rows = list(reader)

    workbook = Workbook()
    summary = workbook.active
    summary.title = "Summary"
    telemetry = workbook.create_sheet("Telemetry")

    title_fill = PatternFill(fill_type="solid", fgColor="17365D")
    header_fill = PatternFill(fill_type="solid", fgColor="D9EAF7")
    title_font = Font(bold=True, color="FFFFFF", size=14)
    header_font = Font(bold=True, color="17365D")

    summary.merge_cells("A1:C1")
    summary["A1"] = "Motor Test Bench — отчёт испытания"
    summary["A1"].font = title_font
    summary["A1"].fill = title_fill
    summary["A1"].alignment = Alignment(vertical="center")
    summary.row_dimensions[1].height = 25
    summary["A2"] = f"Файл исходных данных: {csv_path.name}"

    summary.append([])
    summary.append(["Показатель", "Значение", "Единица"])
    for cell in summary[4]:
        cell.font = header_font
        cell.fill = header_fill

    has_validity_flag = "measurements_valid" in headers
    valid_rows = [row for row in rows if _is_valid_measurement(row, has_validity_flag)]
    timestamps = [
        parsed
        for row in rows
        if (parsed := _parse_timestamp(row.get("timestamp"))) is not None
    ]
    duration_s = (
        round((max(timestamps) - min(timestamps)).total_seconds(), 3)
        if len(timestamps) >= 2
        else None
    )

    summary_rows: list[tuple[str, Any, str]] = [
        ("Всего отсчётов", len(rows), "шт."),
        ("Достоверных отсчётов", len(valid_rows), "шт."),
        ("Недостоверных отсчётов", len(rows) - len(valid_rows), "шт."),
        ("Длительность", duration_s, "с"),
        ("Начало записи (UTC)", min(timestamps) if timestamps else None, ""),
        ("Окончание записи (UTC)", max(timestamps) if timestamps else None, ""),
    ]
    for label, field, unit, operation in METRICS:
        summary_rows.append((label, _metric_value(valid_rows, field, operation), unit))

    for row in summary_rows:
        summary.append(list(row))

    notes_row = len(summary_rows) + 6
    summary.cell(notes_row, 1, "Примечание")
    summary.cell(notes_row, 1).font = header_font
    if has_validity_flag:
        summary.cell(
            notes_row + 1,
            1,
            "В статистику включены только строки measurements_valid=True. "
            "Полный исходный журнал сохранён на листе Telemetry.",
        )
    else:
        summary.cell(
            notes_row + 1,
            1,
            "В исходном CSV отсутствует measurements_valid; "
            "все строки включены в статистику как legacy-данные.",
        )
    summary.merge_cells(
        start_row=notes_row + 1,
        start_column=1,
        end_row=notes_row + 1,
        end_column=3,
    )
    summary.cell(notes_row + 1, 1).alignment = Alignment(wrap_text=True, vertical="top")
    summary.row_dimensions[notes_row + 1].height = 32
    summary.column_dimensions["A"].width = 38
    summary.column_dimensions["B"].width = 22
    summary.column_dimensions["C"].width = 14
    summary.freeze_panes = "A5"

    telemetry.append(headers)
    for row in rows:
        telemetry.append([_excel_value(field, row.get(field)) for field in headers])

    if headers:
        telemetry.freeze_panes = "A2"
        telemetry.auto_filter.ref = telemetry.dimensions
        if rows:
            last_column = get_column_letter(len(headers))
            table = Table(displayName="TelemetryLog", ref=f"A1:{last_column}{len(rows) + 1}")
            table.tableStyleInfo = TableStyleInfo(
                name="TableStyleMedium2",
                showFirstColumn=False,
                showLastColumn=False,
                showRowStripes=True,
                showColumnStripes=False,
            )
            telemetry.add_table(table)

        for column_index, field in enumerate(headers, start=1):
            letter = get_column_letter(column_index)
            sample_end = min(len(rows) + 2, 102)
            values = [
                str(telemetry.cell(row, column_index).value or "")
                for row in range(1, sample_end)
            ]
            max_width = max((len(value) for value in values), default=10) + 2
            telemetry.column_dimensions[letter].width = min(max_width, 36)
            if field == "timestamp":
                for cell in telemetry.iter_cols(
                    min_col=column_index, max_col=column_index, min_row=2
                ):
                    for item in cell:
                        if isinstance(item.value, datetime):
                            item.number_format = "yyyy-mm-dd hh:mm:ss.000"
            elif field in NUMERIC_FIELDS:
                number_format = "0" if field == "hx711_raw" else "0.000"
                for cell in telemetry.iter_cols(
                    min_col=column_index, max_col=column_index, min_row=2
                ):
                    for item in cell:
                        item.number_format = number_format

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
