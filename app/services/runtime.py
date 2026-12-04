from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path

from app.config import LOG_DIR, TELEMETRY_PERIOD_S
from app.devices.serial import SerialBench
from app.devices.simulator import SimulatedBench
from app.models import BenchState, Telemetry, TestMode, TestStartRequest
from app.services.reports import build_xlsx_report
from app.services.safety import SafetyMonitor
from app.services.storage import CsvSessionLogger


class BenchRuntime:
    def __init__(self, log_dir: Path = LOG_DIR) -> None:
        self.device = SimulatedBench()
        self.logger = CsvSessionLogger(log_dir)
        self.safety = SafetyMonitor()
        self.state = BenchState.DISCONNECTED
        self.latest = Telemetry()
        self.active_test_id: str | None = None
        self.active_test_mode: TestMode | None = None
        self.last_error: str | None = None
        self.last_control_at = time.monotonic()
        self.test_started_at: float | None = None
        self.test_task: asyncio.Task | None = None
        self.telemetry_task: asyncio.Task | None = None
        self.subscribers: set[asyncio.Queue[dict]] = set()
        self._lock = asyncio.Lock()
        self._closed = False
        self._device_connecting = False

    async def start(self) -> None:
        self.telemetry_task = asyncio.create_task(self._telemetry_loop(), name="telemetry-loop")

    async def close(self) -> None:
        self._closed = True
        if self.test_task and not self.test_task.done():
            self.test_task.cancel()
            try:
                await self.test_task
            except asyncio.CancelledError:
                pass
        try:
            try:
                await self.device.stop()
            except Exception as exc:  # noqa: BLE001 - shutdown must still release UART
                self.last_error = f"STOP не подтверждён при завершении приложения: {exc}"
            finally:
                await self.device.close()
        finally:
            self.logger.close()
        if self.telemetry_task:
            self.telemetry_task.cancel()
            try:
                await self.telemetry_task
            except asyncio.CancelledError:
                pass

    async def connect(self, mode: str = "simulator", port: str | None = None) -> dict:
        if mode not in {"simulator", "serial"}:
            raise ValueError("Неизвестный тип устройства")
        if mode == "serial" and not port:
            raise ValueError("Для Serial-подключения необходимо выбрать COM-порт")

        async with self._lock:
            current_mode = getattr(self.device, "mode", "simulator")
            changing_device = mode != current_mode or (
                mode == "serial" and getattr(self.device, "port", None) != port
            )
            if changing_device and self.active_test_id:
                raise RuntimeError("Нельзя сменить устройство во время испытания")
            if changing_device and self.state == BenchState.ERROR and self.device.connected:
                raise RuntimeError(
                    "Нельзя сменить устройство при активной аварийной защёлке. "
                    "Сначала устраните причину E-Stop."
                )
            if changing_device and self.device.connected:
                await self.device.stop()
                await self.device.close()
            if changing_device:
                self.device = SerialBench(port or "") if mode == "serial" else SimulatedBench()

            self._device_connecting = True
            try:
                await self.device.connect()
                sample = await self.device.read_telemetry()
            finally:
                self._device_connecting = False
            if sample.emergency_stop or sample.safety_message:
                self.state = BenchState.ERROR
                self.last_error = sample.safety_message or "Аварийная защёлка активна"
            elif self.state == BenchState.ERROR:
                # A connect request is not an acknowledgement/reset of a fault.
                pass
            elif self.active_test_id:
                # Repeated connect requests must not change an active test state.
                self.state = BenchState.RUNNING
            else:
                self.state = BenchState.READY
                self.last_error = None

            sample.connected = self.device.connected
            sample.state = self.state
            sample.device_mode = mode
            sample.control_enabled = self.device.control_enabled
            self.latest = sample
            self.last_control_at = time.monotonic()
        return self.status()

    async def disconnect(self) -> dict:
        stop_error: str | None = None
        try:
            await self.abort_test(reason=None, aborted=True)
        except Exception as exc:  # noqa: BLE001 - always close the transport below
            stop_error = f"Не удалось подтвердить остановку перед отключением: {exc}"

        async with self._lock:
            try:
                await self.device.stop()
            except Exception as exc:  # noqa: BLE001 - preserve error but close transport
                stop_error = stop_error or f"Не удалось подтвердить STOP: {exc}"
            finally:
                await self.device.close()

            self.state = BenchState.ERROR if stop_error else BenchState.DISCONNECTED
            if stop_error:
                self.last_error = stop_error
            disconnect_updates = {
                "connected": False,
                "state": self.state,
                "measurements_valid": False,
            }
            if stop_error is None:
                # Only clear output telemetry after the device positively acknowledged STOP.
                disconnect_updates.update({
                    "armed": False,
                    "esc_output_active": False,
                    "commanded_throttle": 0.0,
                    "actual_throttle": 0.0,
                })
            self.latest = self.latest.model_copy(update=disconnect_updates)
        return self.status()

    async def set_throttle(self, value: float) -> dict:
        async with self._lock:
            if self.state in (BenchState.DISCONNECTED, BenchState.ERROR):
                raise RuntimeError("Стенд не готов к управлению")
            if not self.device.control_enabled:
                raise RuntimeError(
                    "Управление приводом отключено для Serial-устройства до согласования протокола"
                )
            if self.active_test_id and self.test_task and not self.test_task.done():
                raise RuntimeError("Ручное управление заблокировано во время Linear/Step теста")
            await self.device.set_throttle(value)
            self.last_control_at = time.monotonic()
            if self.active_test_id:
                self.state = BenchState.RUNNING
                self.device.state = BenchState.RUNNING
        return self.status()

    async def stop(self) -> dict:
        stop_error: str | None = None
        try:
            await self.abort_test(reason=None, aborted=True)
        except Exception as exc:  # noqa: BLE001 - preserve failure in the runtime state
            stop_error = f"Не удалось подтвердить остановку сценария: {exc}"

        async with self._lock:
            was_faulted = self.state == BenchState.ERROR
            try:
                await self.device.stop()
                was_faulted = was_faulted or self.device.state == BenchState.ERROR
            except Exception as exc:  # noqa: BLE001 - do not report a successful stop
                stop_error = stop_error or f"Контроллер не подтвердил STOP: {exc}"

            if stop_error:
                self.state = BenchState.ERROR
                self.device.state = BenchState.ERROR
                self.last_error = stop_error
            elif was_faulted:
                self.state = BenchState.ERROR
                self.device.state = BenchState.ERROR
            elif self.device.connected:
                self.state = BenchState.READY
                self.device.state = BenchState.READY
            else:
                self.state = BenchState.DISCONNECTED
        return self.status()

    async def tare(self) -> dict:
        async with self._lock:
            if not self.device.connected:
                raise RuntimeError("Сначала подключите контроллер")
            if self.active_test_id:
                raise RuntimeError("Тарирование запрещено во время испытания")
            if not self.device.control_enabled:
                raise RuntimeError("Тарирование реального датчика пока не разрешено")
            await self.device.tare()
            self.last_control_at = time.monotonic()
        return self.status()

    async def calibrate(self, known_grams: float) -> dict:
        async with self._lock:
            if not self.device.connected:
                raise RuntimeError("Сначала подключите контроллер")
            if self.active_test_id:
                raise RuntimeError("Калибровка запрещена во время испытания")
            if not self.device.control_enabled:
                raise RuntimeError("Калибровка реального датчика пока не разрешена")
            await self.device.calibrate(known_grams)
            self.last_control_at = time.monotonic()
        return self.status()

    async def start_test(self, request: TestStartRequest) -> dict:
        async with self._lock:
            if not self.device.connected:
                raise RuntimeError("Сначала подключите контроллер")
            if not self.device.control_enabled:
                raise RuntimeError("Автоматические тесты заблокированы для Serial-устройства")
            if self.active_test_id:
                raise RuntimeError("Испытание уже выполняется")

            test_id = uuid.uuid4().hex[:12]
            self.active_test_id = test_id
            self.active_test_mode = request.mode
            self.test_started_at = time.monotonic()
            self.last_control_at = time.monotonic()
            self.logger.start(prefix=test_id)
            try:
                if request.mode == TestMode.MANUAL:
                    await self.device.set_throttle(0.0)
                else:
                    self.test_task = asyncio.create_task(
                        self._run_profile(request), name=f"test-{test_id}"
                    )
            except Exception as exc:
                self.active_test_id = None
                self.active_test_mode = None
                self.test_task = None
                self.logger.close()
                self.state = BenchState.ERROR
                self.device.state = BenchState.ERROR
                self.last_error = f"Не удалось начать испытание: {exc}"
                try:
                    await self.device.stop()
                except Exception as stop_exc:
                    self.last_error += f"; STOP не подтверждён: {stop_exc}"
                self.state = BenchState.ERROR
                self.device.state = BenchState.ERROR
                raise RuntimeError(self.last_error) from exc

            self.state = BenchState.RUNNING
            self.device.state = BenchState.RUNNING
            return self.status()

    async def abort_test(self, reason: str | None = None, aborted: bool = True) -> None:
        task = self.test_task
        self.test_task = None
        if task and task is not asyncio.current_task() and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        if self.active_test_id:
            try:
                await self.device.stop()
            except Exception as exc:
                # Never report an aborted/completed test when STOP was not confirmed.
                self.state = BenchState.ERROR
                self.device.state = BenchState.ERROR
                stop_error = f"STOP не подтверждён после испытания: {exc}"
                self.last_error = f"{reason}; {stop_error}" if reason else stop_error
                raise RuntimeError(stop_error) from exc
            finally:
                self.active_test_id = None
                self.active_test_mode = None
                self.logger.close()

            if reason and aborted:
                self.last_error = reason
                self.state = BenchState.ERROR
                self.device.state = BenchState.ERROR
            else:
                self.state = BenchState.ABORTED if aborted else BenchState.COMPLETED
                self.device.state = self.state

    async def _run_profile(self, request: TestStartRequest) -> None:
        try:
            if request.mode == TestMode.LINEAR:
                start = time.monotonic()
                duration = request.duration_seconds
                while True:
                    elapsed = time.monotonic() - start
                    fraction = min(1.0, elapsed / duration)
                    await self.device.set_throttle(request.target_throttle_percent * fraction)
                    self.last_control_at = time.monotonic()
                    if fraction >= 1.0:
                        break
                    await asyncio.sleep(0.05)
            elif request.mode == TestMode.STEP:
                for step in request.steps:
                    await self.device.set_throttle(step.throttle_percent)
                    until = time.monotonic() + step.hold_seconds
                    while time.monotonic() < until:
                        self.last_control_at = time.monotonic()
                        await asyncio.sleep(0.25)
            await self._finish_test()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            reason = f"Ошибка сценария: {exc}"
            self.last_error = reason
            try:
                await self.abort_test(reason=reason, aborted=True)
            except Exception as stop_exc:
                self.last_error = f"{reason}; {stop_exc}"
                self.state = BenchState.ERROR
                self.device.state = BenchState.ERROR

    async def _finish_test(self) -> None:
        await self.device.stop()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and self.latest.actual_throttle > 0.2:
            self.last_control_at = time.monotonic()
            await asyncio.sleep(0.05)
        self.logger.close()
        self.active_test_id = None
        self.active_test_mode = None
        self.state = BenchState.COMPLETED
        self.device.state = BenchState.COMPLETED
        self.test_task = None

    async def _telemetry_loop(self) -> None:
        while not self._closed:
            started = time.monotonic()
            if self._device_connecting:
                await asyncio.sleep(TELEMETRY_PERIOD_S)
                continue
            try:
                sample = await self.device.read_telemetry()
                if sample.emergency_stop or sample.state == BenchState.ERROR:
                    self.state = BenchState.ERROR
                    self.last_error = sample.safety_message or (
                        "Контроллер сообщил об аварийном состоянии"
                    )
                    self.device.state = BenchState.ERROR
                sample.state = self.state
                sample.connected = self.device.connected
                sample.device_mode = self.device.mode
                sample.control_enabled = self.device.control_enabled
                sample.stop_enabled = self.device.stop_enabled
                elapsed = time.monotonic() - self.test_started_at if self.test_started_at else 0.0
                command_age = time.monotonic() - self.last_control_at
                if self.active_test_id:
                    # Simulator models a healthy control-link heartbeat. A real Serial
                    # adapter must update this only after receiving valid device heartbeats.
                    self.last_control_at = time.monotonic()
                    command_age = 0.0
                    reason = self.safety.inspect(sample, elapsed, command_age)
                    if reason:
                        self.device.set_emergency_stop(reason)
                        self.state = BenchState.ERROR
                        self.last_error = reason
                        await self.abort_test(reason=reason, aborted=True)
                        self.state = BenchState.ERROR
                        self.device.state = BenchState.ERROR
                        sample = await self.device.read_telemetry()
                        sample.state = self.state
                self.latest = sample
                if self.logger.active and self.active_test_id:
                    self.logger.write(sample)
                payload = sample.model_dump(mode="json")
                for queue in tuple(self.subscribers):
                    if queue.full():
                        try:
                            queue.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    try:
                        queue.put_nowait(payload)
                    except asyncio.QueueFull:
                        pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.last_error = f"Telemetry error: {exc}"
                if getattr(self.device, "mode", "simulator") == "serial":
                    self.state = BenchState.ERROR
                    self.device.state = BenchState.ERROR
                    fault_sample = self.latest.model_copy(update={
                        "connected": False,
                        "state": BenchState.ERROR,
                        "device_mode": "serial",
                        "control_enabled": False,
                        "measurements_valid": False,
                        "safety_message": self.last_error,
                    })
                    self.latest = fault_sample
                    payload = fault_sample.model_dump(mode="json")
                    for queue in tuple(self.subscribers):
                        if queue.full():
                            try:
                                queue.get_nowait()
                            except asyncio.QueueEmpty:
                                pass
                        try:
                            queue.put_nowait(payload)
                        except asyncio.QueueFull:
                            pass
            elapsed_loop = time.monotonic() - started
            await asyncio.sleep(max(0.0, TELEMETRY_PERIOD_S - elapsed_loop))

    def status(self) -> dict:
        mode = self.device.mode
        stop_enabled = self.device.connected and self.device.stop_enabled
        telemetry = self.latest.model_copy(update={
            "connected": self.device.connected,
            "state": self.state,
            "device_mode": mode,
            "control_enabled": self.device.control_enabled,
            "stop_enabled": stop_enabled,
            "measurements_valid": self.device.connected and self.latest.measurements_valid,
        })
        return {
            "device": mode,
            "connected": self.device.connected,
            "state": self.state.value,
            "telemetry": telemetry.model_dump(mode="json"),
            "active_test_id": self.active_test_id,
            "active_test_mode": (
                self.active_test_mode.value if self.active_test_mode is not None else None
            ),
            "last_error": self.last_error,
            "control_enabled": self.device.control_enabled,
            "stop_enabled": stop_enabled,
            "port": getattr(self.device, "port", None),
            "simulator_only": mode == "simulator",
        }

    def subscribe(self) -> asyncio.Queue[dict]:
        queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=4)
        self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict]) -> None:
        self.subscribers.discard(queue)

    def list_files(self) -> list[dict]:
        return self.logger.list_files()

    def export_xlsx(self, filename: str) -> bytes:
        path = self.logger.resolve(filename)
        return build_xlsx_report(path)
