from __future__ import annotations

import asyncio
import random
import time
from pathlib import Path
from typing import Any

from app.services.logger import CsvSessionLogger


class BenchService:
    """Simulation-first bench service; all generated measurements are synthetic."""

    TICK_SECONDS = 0.05  # 20 Hz

    def __init__(self, log_dir: Path) -> None:
        self.log_dir = log_dir
        self.connected = False
        self.simulated = True
        self.state = "DISCONNECTED"
        self.test_state = "IDLE"
        self.test_mode: str | None = None
        self.commanded_throttle = 0.0
        self.actual_throttle = 0.0
        self.voltage_v = 0.0
        self.current_a = 0.0
        self.power_w = 0.0
        self.thrust_g = 0.0
        self.rpm = 0.0
        self.temperature_c = 25.0
        self.emergency_stop = False
        self.fault: str | None = None
        self._tare_offset_g = 0.0
        self._calibration_factor = 1.0
        self._ambient_c = 25.0
        self._random = random.Random()
        self._loop_task: asyncio.Task | None = None
        self._test_task: asyncio.Task | None = None
        self._logger: CsvSessionLogger | None = None
        self._subscribers: set[asyncio.Queue] = set()

    def snapshot(self) -> dict[str, Any]:
        specific = self.thrust_g / self.power_w if self.power_w > 0.5 else 0.0
        return {
            "timestamp": time.time(),
            "connected": self.connected,
            "simulated": self.simulated,
            "state": self.state,
            "test_state": self.test_state,
            "test_mode": self.test_mode,
            "commanded_throttle": round(self.commanded_throttle, 2),
            "actual_throttle": round(self.actual_throttle, 2),
            "voltage_v": round(self.voltage_v, 3),
            "current_a": round(self.current_a, 3),
            "power_w": round(self.power_w, 3),
            "thrust_g": round(self.thrust_g, 2),
            "rpm": round(self.rpm, 1),
            "temperature_c": round(self.temperature_c, 2),
            "specific_thrust_g_per_w": round(specific, 3),
            "emergency_stop": self.emergency_stop,
            "fault": self.fault,
        }

    async def connect_simulator(self) -> dict[str, Any]:
        if self.connected:
            return self.snapshot()
        self.connected = True
        self.state = "READY"
        self.fault = None
        self._loop_task = asyncio.create_task(self._tick_loop(), name="bench-simulator")
        return self.snapshot()

    async def disconnect(self) -> dict[str, Any]:
        await self.stop()
        self.connected = False
        self.state = "DISCONNECTED"
        if self._loop_task and not self._loop_task.done():
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
        self._loop_task = None
        self.actual_throttle = 0.0
        self._zero_measurements()
        self._publish()
        return self.snapshot()

    async def set_throttle(self, value: float) -> dict[str, Any]:
        self._ensure_operable()
        if self.test_state == "RUNNING":
            raise RuntimeError("Manual throttle is locked while a test is running")
        self.commanded_throttle = float(value)
        return self.snapshot()

    async def stop(self) -> dict[str, Any]:
        if self.test_state == "RUNNING":
            await self.abort_test()
        self.commanded_throttle = 0.0
        if self.connected and not self.emergency_stop:
            self.state = "READY"
        return self.snapshot()

    async def trigger_emergency_stop(self) -> dict[str, Any]:
        self.emergency_stop = True
        self.commanded_throttle = 0.0
        self.state = "EMERGENCY_STOP"
        if self.test_state == "RUNNING":
            await self.abort_test()
        self.state = "EMERGENCY_STOP"
        self._publish()
        return self.snapshot()

    def reset_emergency_stop(self) -> dict[str, Any]:
        if not self.connected:
            raise RuntimeError("Connect the simulator before resetting its software latch")
        self.emergency_stop = False
        self.fault = None
        self.state = "READY"
        return self.snapshot()

    def tare(self) -> dict[str, Any]:
        self._ensure_connected()
        self._tare_offset_g = self._raw_thrust()
        self.thrust_g = 0.0
        return self.snapshot()

    def calibrate(self, factor: float) -> dict[str, Any]:
        self._ensure_connected()
        self._calibration_factor = float(factor)
        return self.snapshot()

    async def start_test(
        self,
        mode: str,
        target_percent: float,
        duration_s: float,
        steps: list[float],
        hold_s: float,
    ) -> dict[str, Any]:
        self._ensure_operable()
        if self.test_state == "RUNNING":
            raise RuntimeError("A test is already running")
        if not 0 <= target_percent <= 100:
            raise ValueError("target_percent must be between 0 and 100")
        if mode not in {"linear", "step"}:
            raise ValueError("Unsupported test mode")

        self.test_mode = mode
        self.test_state = "RUNNING"
        self.state = "TEST_RUNNING"
        self._logger = CsvSessionLogger(self.log_dir)
        session = {
            "session_id": self._logger.session_id,
            "filename": self._logger.path.name,
            "mode": mode,
        }
        self._test_task = asyncio.create_task(
            self._run_test(mode, target_percent, duration_s, steps, hold_s),
            name="bench-test-engine",
        )
        return session

    async def abort_test(self) -> dict[str, Any]:
        task = self._test_task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        else:
            self.commanded_throttle = 0.0
            self.test_state = "ABORTED"
            self.state = "READY" if self.connected else "DISCONNECTED"
            self._close_logger()
        return self.snapshot()

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    def list_logs(self) -> list[dict[str, Any]]:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        files = sorted(
            self.log_dir.glob("*.csv"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        return [
            {"name": file.name, "size": file.stat().st_size, "modified": file.stat().st_mtime}
            for file in files
        ]

    def log_path(self, name: str) -> Path:
        if Path(name).name != name or not name.endswith(".csv"):
            raise ValueError("Invalid log filename")
        path = self.log_dir / name
        if not path.is_file():
            raise FileNotFoundError(name)
        return path

    async def close(self) -> None:
        await self.abort_test()
        await self.disconnect()

    async def _run_test(
        self,
        mode: str,
        target_percent: float,
        duration_s: float,
        steps: list[float],
        hold_s: float,
    ) -> None:
        try:
            if mode == "linear":
                intervals = max(1, int(duration_s / 0.1))
                for index in range(intervals + 1):
                    self._ensure_operable()
                    self.commanded_throttle = target_percent * index / intervals
                    await asyncio.sleep(duration_s / intervals)
            else:
                for value in steps:
                    self._ensure_operable()
                    self.commanded_throttle = value
                    await asyncio.sleep(hold_s)
            self.test_state = "COMPLETED"
        except asyncio.CancelledError:
            self.test_state = "ABORTED"
            raise
        except RuntimeError as error:
            self.test_state = "ABORTED"
            self.fault = str(error)
        finally:
            self.commanded_throttle = 0.0
            self._close_logger()
            self._test_task = None
            if not self.emergency_stop:
                self.state = "READY" if self.connected else "DISCONNECTED"

    async def _tick_loop(self) -> None:
        try:
            while self.connected:
                if self.emergency_stop:
                    self.commanded_throttle = 0.0

                max_step = 4.0  # percentage points per 50 ms; simulator-only ramp
                delta = self.commanded_throttle - self.actual_throttle
                self.actual_throttle += max(-max_step, min(max_step, delta))
                ratio = max(0.0, min(1.0, self.actual_throttle / 100.0))

                self.current_a = 18.0 * ratio * ratio if ratio > 0 else 0.0
                self.voltage_v = max(0.0, 24.0 - 0.035 * self.current_a)
                self.power_w = self.voltage_v * self.current_a
                self.rpm = max(
                    0.0,
                    16500.0 * ratio + self._random.uniform(-18, 18) * ratio,
                )
                self.thrust_g = max(
                    0.0,
                    (
                        3100.0 * ratio * ratio
                        + self._random.uniform(-8, 8) * ratio
                        - self._tare_offset_g
                    )
                    * self._calibration_factor,
                )
                heating = 0.004 * self.current_a
                cooling = 0.001 * (self.temperature_c - self._ambient_c)
                self.temperature_c = max(25.0, self.temperature_c + heating - cooling)

                sample = self.snapshot()
                if self._logger:
                    self._logger.write(sample)
                self._publish(sample)
                await asyncio.sleep(self.TICK_SECONDS)
        except asyncio.CancelledError:
            raise

    def _raw_thrust(self) -> float:
        ratio = max(0.0, min(1.0, self.actual_throttle / 100.0))
        return 3100.0 * ratio * ratio

    def _publish(self, sample: dict[str, Any] | None = None) -> None:
        payload = sample or self.snapshot()
        for queue in tuple(self._subscribers):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def _zero_measurements(self) -> None:
        self.voltage_v = 0.0
        self.current_a = 0.0
        self.power_w = 0.0
        self.thrust_g = 0.0
        self.rpm = 0.0

    def _close_logger(self) -> None:
        if self._logger:
            self._logger.close()
            self._logger = None

    def _ensure_connected(self) -> None:
        if not self.connected:
            raise RuntimeError("Bench is not connected")

    def _ensure_operable(self) -> None:
        self._ensure_connected()
        if self.emergency_stop:
            raise RuntimeError("Software emergency-stop latch is active")
