from app.models import Telemetry
from app.services.safety import SafetyLimits, SafetyMonitor


def test_safety_monitor_reports_current_and_temperature_limits() -> None:
    monitor = SafetyMonitor(SafetyLimits(max_current_a=10, max_temperature_c=60))
    assert "току" in monitor.inspect(Telemetry(current_a=11), 0, 0)
    assert "Перегрев" in monitor.inspect(Telemetry(temperature_c=61), 0, 0)
    assert monitor.inspect(Telemetry(current_a=2, temperature_c=30), 1, 0) is None
