from __future__ import annotations

import csv
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import Workbook
from pydantic import BaseModel, Field, model_validator

from app.services.bench import BenchService

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_LOG_DIR = Path.cwd() / "data" / "logs"


class ConnectRequest(BaseModel):
    mode: Literal["simulator"] = "simulator"


class ThrottleRequest(BaseModel):
    percent: float = Field(ge=0, le=100)


class CalibrateRequest(BaseModel):
    factor: float = Field(gt=0, le=1000)


class TestStartRequest(BaseModel):
    mode: Literal["linear", "step"] = "linear"
    target_percent: float = Field(default=80, ge=0, le=100)
    duration_s: float = Field(default=10, gt=0, le=3600)
    steps: list[float] = Field(default_factory=lambda: [20, 40, 60, 80])
    hold_s: float = Field(default=3, gt=0, le=600)

    @model_validator(mode="after")
    def validate_steps(self) -> TestStartRequest:
        if not self.steps:
            raise ValueError("steps must contain at least one throttle value")
        if any(value < 0 or value > 100 for value in self.steps):
            raise ValueError("every step must be between 0 and 100")
        return self


def create_app(log_dir: Path | None = None) -> FastAPI:
    actual_log_dir = log_dir or DEFAULT_LOG_DIR
    bench = BenchService(actual_log_dir)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await bench.close()

    app = FastAPI(
        title="Motor Test Bench API",
        version="0.1.0",
        description="Simulation-first API for the automated motor test bench.",
        lifespan=lifespan,
    )
    app.state.bench = bench
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(BASE_DIR / "static" / "index.html")

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True, "application": "motor-test-bench", "mode": "simulation-first"}

    @app.post("/connect")
    async def connect(request: ConnectRequest) -> dict:
        return await bench.connect_simulator()

    @app.post("/disconnect")
    async def disconnect() -> dict:
        return await bench.disconnect()

    @app.post("/throttle")
    async def throttle(request: ThrottleRequest) -> dict:
        try:
            return await bench.set_throttle(request.percent)
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/stop")
    async def stop() -> dict:
        return await bench.stop()

    @app.post("/emergency-stop")
    async def emergency_stop() -> dict:
        return await bench.trigger_emergency_stop()

    @app.post("/reset-emergency-stop")
    async def reset_emergency_stop() -> dict:
        try:
            return bench.reset_emergency_stop()
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/tare")
    async def tare() -> dict:
        try:
            return bench.tare()
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/calibrate")
    async def calibrate(request: CalibrateRequest) -> dict:
        try:
            return bench.calibrate(request.factor)
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/test/start")
    async def test_start(request: TestStartRequest) -> dict:
        try:
            session = await bench.start_test(
                request.mode,
                request.target_percent,
                request.duration_s,
                request.steps,
                request.hold_s,
            )
            return {"started": True, "session": session, "status": bench.snapshot()}
        except (RuntimeError, ValueError) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/test/abort")
    async def test_abort() -> dict:
        return await bench.abort_test()

    @app.get("/status")
    async def status() -> dict:
        return bench.snapshot()

    @app.get("/files")
    async def files() -> dict:
        return {"files": bench.list_logs()}

    @app.get("/files/{filename}/download")
    async def download_csv(filename: str) -> FileResponse:
        try:
            path = bench.log_path(filename)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail="Log file not found") from error
        return FileResponse(path, filename=path.name, media_type="text/csv")

    @app.get("/files/{filename}/xlsx")
    async def download_xlsx(filename: str) -> FileResponse:
        try:
            source = bench.log_path(filename)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail="Log file not found") from error

        target = source.with_suffix(".xlsx")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Telemetry"
        with source.open("r", newline="", encoding="utf-8") as file:
            for row in csv.reader(file):
                sheet.append(row)
        workbook.save(target)
        return FileResponse(
            target,
            filename=target.name,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @app.websocket("/ws")
    async def telemetry_socket(websocket: WebSocket) -> None:
        await websocket.accept()
        queue = bench.subscribe()
        try:
            await websocket.send_json(bench.snapshot())
            while True:
                sample = await queue.get()
                await websocket.send_json(sample)
        except WebSocketDisconnect:
            pass
        finally:
            bench.unsubscribe(queue)

    return app


app = create_app()
