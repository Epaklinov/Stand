from __future__ import annotations

import random
import time
from datetime import UTC, datetime

from app.models import BenchState, Telemetry


class SimulatedBench:
    """Synthetic motor/load simulator. It never touches physical hardware."""

    mode = "simulator"
    control_enabled = True
    stop_enabled = True

    def __init__(self) -> None:
        self.connected = False
        self.commanded_throttle = 0.0
        self.actual_throttle = 0.0
        self._last_update = time.monotonic()
        self._tare_offset_g = 0.0
        self._thrust_scale = 1.0
        self._temperature = 22.0
        self._rng = random.Random(2026)
        self._emergency_stop = False
        self._safety_message: str | None = None
        self.state = BenchState.DISCONNECTED

    async def connect(self) -> None:
        if self.connected:
            return
        self.connected = True
        # A latched safety stop must not be cleared by a repeated connect request.
        self.state = BenchState.ERROR if self._emergency_stop else BenchState.READY
        self._last_update = time.monotonic()

    async def close(self) -> None:
        await self.stop()
        self.connected = False
        self.state = BenchState.DISCONNECTED

    async def set_throttle(self, value: float) -> None:
        if not self.connected:
            raise RuntimeError("Контроллер не подключён")
        if self._emergency_stop:
            raise RuntimeError(
                "Команда отклонена: активна "
                "аварийная остановка"
            )
        if not 0 <= value <= 100:
            raise ValueError(
                "Газ должен находиться в диапазоне 0..100%"
            )
        self.commanded_throttle = float(value)
        if self.state not in (BenchState.RUNNING, BenchState.STOPPING):
            self.state = BenchState.READY

    async def stop(self) -> None:
        self.commanded_throttle = 0.0
        self.state = BenchState.READY if self.connected else BenchState.DISCONNECTED

    async def tare(self) -> None:
        sample = await self.read_telemetry()
        self._tare_offset_g = sample.thrust_g + self._tare_offset_g

    async def calibrate(self, known_grams: float) -> None:
        if known_grams <= 0:
            raise ValueError(
                "Эталонная масса должна быть больше нуля"
            )
        raw_thrust = self._raw_thrust(self.actual_throttle)
        if raw_thrust <= 1:
            raise RuntimeError(
                "Для калибровки симулятора "
                "установите газ выше 5%"
            )
        self._thrust_scale = known_grams / raw_thrust

    def set_emergency_stop(self, message: str) -> None:
        self._emergency_stop = True
        self._safety_message = message
        self.commanded_throttle = 0.0
        self.actual_throttle = 0.0
        self.state = BenchState.ERROR

    async def read_telemetry(self) -> Telemetry:
        now = time.monotonic()
        dt = max(0.0, min(now - self._last_update, 0.25))
        self._last_update = now
        max_delta = 65.0 * dt
        delta = self.commanded_throttle - self.actual_throttle
        self.actual_throttle += max(-max_delta, min(max_delta, delta))

        thrust = max(
            0.0,
            self._raw_thrust(self.actual_throttle) * self._thrust_scale
            - self._tare_offset_g,
        )
        voltage = max(19.0, 24.0 - 0.025 * self.actual_throttle)
        current = 0.18 + 0.0028 * self.actual_throttle**1.65 if self.actual_throttle > 0 else 0.08
        current = max(0.0, current + self._rng.uniform(-0.025, 0.025))
        power = voltage * current
        rpm = 0.0 if self.actual_throttle < 2 else 900.0 + 92.0 * self.actual_throttle
        rpm += self._rng.uniform(-35.0, 35.0) if rpm else 0.0

        heat_target = 22.0 + 0.40 * current**1.25
        self._temperature += (heat_target - self._temperature) * min(1.0, dt / 18.0)
        self._temperature += self._rng.uniform(-0.035, 0.035)
        efficiency = thrust / power if power > 0.5 else 0.0
        raw = int(100_000 + thrust * 120)

        return Telemetry(
            timestamp=datetime.now(UTC),
            connected=self.connected,
            state=self.state,
            commanded_throttle=round(self.commanded_throttle, 2),
            actual_throttle=round(self.actual_throttle, 2),
            thrust_g=round(thrust + self._rng.uniform(-1.5, 1.5), 2),
            rpm=round(max(0.0, rpm), 1),
            voltage_v=round(voltage, 3),
            current_a=round(current, 3),
            power_w=round(power, 3),
            temperature_c=round(self._temperature, 2),
            efficiency_g_w=round(efficiency, 2),
            hx711_raw=raw,
            emergency_stop=self._emergency_stop,
            safety_message=self._safety_message,
            measurements_valid=self.connected,
        )

    @staticmethod
    def _raw_thrust(throttle: float) -> float:
        # Illustrative non-linear characteristic; not a motor calibration curve.
        return 0.105 * throttle**2 + 0.45 * throttle
