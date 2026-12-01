from __future__ import annotations

from dataclasses import dataclass

from app.models import Telemetry


@dataclass(frozen=True, slots=True)
class SafetyLimits:
    max_current_a: float = 30.0
    max_temperature_c: float = 80.0
    max_test_seconds: float = 300.0
    command_timeout_s: float = 1.5


class SafetyMonitor:
    """Simulation-level guardrails, not a certified or hardware safety system."""

    def __init__(self, limits: SafetyLimits | None = None) -> None:
        self.limits = limits or SafetyLimits()

    def inspect(self, telemetry: Telemetry, elapsed_s: float, command_age_s: float) -> str | None:
        if telemetry.current_a > self.limits.max_current_a:
            return f"Перегрузка по току: {telemetry.current_a:.1f} А"
        if telemetry.temperature_c > self.limits.max_temperature_c:
            return f"Перегрев: {telemetry.temperature_c:.1f} °C"
        if elapsed_s > self.limits.max_test_seconds:
            return "Превышено максимальное время испытания"
        if command_age_s > self.limits.command_timeout_s and telemetry.actual_throttle > 0:
            return "Нет обновления управляющих команд"
        return None
