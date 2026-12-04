from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class BenchState(StrEnum):
    DISCONNECTED = "disconnected"
    CONNECTED = "connected"
    READY = "ready"
    RUNNING = "running"
    STOPPING = "stopping"
    COMPLETED = "completed"
    ABORTED = "aborted"
    ERROR = "error"


class TestMode(StrEnum):
    MANUAL = "manual"
    LINEAR = "linear"
    STEP = "step"


class StepPoint(BaseModel):
    throttle_percent: float = Field(ge=0, le=100)
    hold_seconds: float = Field(gt=0, le=300)


class TestStartRequest(BaseModel):
    mode: TestMode
    duration_seconds: float = Field(default=10, gt=0, le=300)
    target_throttle_percent: float = Field(default=50, ge=0, le=100)
    steps: list[StepPoint] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_steps(self) -> TestStartRequest:
        if self.mode == TestMode.STEP and not self.steps:
            raise ValueError(
                "Для Step-сценария необходимо "
                "задать хотя бы одну ступень"
            )
        return self


class ConnectRequest(BaseModel):
    mode: Literal["simulator", "serial"] = "simulator"
    port: str | None = None

    @model_validator(mode="after")
    def validate_port(self) -> ConnectRequest:
        if self.mode == "serial" and not self.port:
            raise ValueError("Для Serial-подключения необходимо выбрать COM-порт")
        return self


class ThrottleRequest(BaseModel):
    value: float = Field(ge=0, le=100)


class CalibrationRequest(BaseModel):
    # Simulator-only calibration: known reference load in grams.
    known_grams: float = Field(gt=0, le=20_000)


class Telemetry(BaseModel):
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    connected: bool = False
    state: BenchState = BenchState.DISCONNECTED
    commanded_throttle: float = 0.0
    actual_throttle: float = 0.0
    thrust_g: float = 0.0
    rpm: float = 0.0
    voltage_v: float = 24.0
    current_a: float = 0.0
    power_w: float = 0.0
    temperature_c: float = 22.0
    efficiency_g_w: float = 0.0
    hx711_raw: int = 0
    emergency_stop: bool = False
    armed: bool = False
    esc_output_active: bool = False
    safety_message: str | None = None
    device_mode: Literal["simulator", "serial"] = "simulator"
    control_enabled: bool = False
    stop_enabled: bool = False
    measurements_valid: bool = False


class StatusResponse(BaseModel):
    device: Literal["simulator", "serial"] = "simulator"
    connected: bool
    state: BenchState
    telemetry: Telemetry
    active_test_id: str | None = None
    active_test_mode: TestMode | None = None
    last_error: str | None = None
    control_enabled: bool = False
    stop_enabled: bool = False
    port: str | None = None
