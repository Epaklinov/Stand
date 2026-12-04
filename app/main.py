from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response

from app.devices.serial import serial_ports
from app.models import CalibrationRequest, ConnectRequest, TestStartRequest, ThrottleRequest
from app.services.runtime import BenchRuntime


@asynccontextmanager
async def lifespan(app: FastAPI):
    runtime = BenchRuntime()
    app.state.runtime = runtime
    await runtime.start()
    try:
        yield
    finally:
        await runtime.close()


app = FastAPI(
    title="Motor Test Bench API",
    version="0.1.0",
    description="PC application and simulator for an automated motor test bench",
    lifespan=lifespan,
)
DESKTOP_ORIGINS = {
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
    "http://localhost:1420",
    "http://127.0.0.1:1420",
}

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(DESKTOP_ORIGINS),
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=False,
)


@app.middleware("http")
async def restrict_http_origins(request, call_next):
    origin = request.headers.get("origin")
    if (
        request.method != "OPTIONS"
        and origin
        and origin not in DESKTOP_ORIGINS
    ):
        return JSONResponse(
            status_code=403,
            content={"detail": "Origin is not allowed for the local desktop API"},
        )
    return await call_next(request)


def get_runtime() -> BenchRuntime:
    return app.state.runtime


@app.get("/")
async def index() -> dict:
    return {
        "service": "motor-test-bench",
        "client": "native-desktop",
        "api_version": app.version,
    }


@app.get("/health")
async def health() -> dict:
    return {"ok": True, "service": "motor-test-bench", "version": app.version}


@app.get("/ports")
async def ports() -> dict:
    return serial_ports()


@app.post("/connect")
async def connect(request: ConnectRequest = ConnectRequest()) -> dict:
    try:
        return await get_runtime().connect(mode=request.mode, port=request.port)
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/disconnect")
async def disconnect() -> dict:
    try:
        return await get_runtime().disconnect()
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/throttle")
async def throttle(request: ThrottleRequest) -> dict:
    try:
        return await get_runtime().set_throttle(request.value)
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/stop")
async def stop() -> dict:
    return await get_runtime().stop()


@app.post("/tare")
async def tare() -> dict:
    try:
        return await get_runtime().tare()
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/calibrate")
async def calibrate(request: CalibrationRequest) -> dict:
    try:
        return await get_runtime().calibrate(request.known_grams)
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/test/start")
async def test_start(request: TestStartRequest) -> dict:
    try:
        return await get_runtime().start_test(request)
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/test/abort")
async def test_abort() -> dict:
    await get_runtime().abort_test(reason=None, aborted=True)
    return get_runtime().status()


@app.get("/status")
async def status() -> dict:
    return get_runtime().status()


@app.get("/files")
async def files() -> dict:
    return {"files": get_runtime().list_files()}


@app.get("/files/{name}/xlsx")
async def file_xlsx(name: str) -> Response:
    try:
        content = get_runtime().export_xlsx(name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Файл не найден") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{Path(name).stem}.xlsx"'},
    )


@app.get("/files/{name}")
async def file_download(name: str) -> FileResponse:
    try:
        path = get_runtime().logger.resolve(name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Файл не найден") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(path, media_type="text/csv", filename=path.name)


@app.websocket("/ws")
async def websocket_telemetry(websocket: WebSocket) -> None:
    origin = websocket.headers.get("origin")
    if origin and origin not in DESKTOP_ORIGINS:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    runtime = get_runtime()
    queue = runtime.subscribe()
    try:
        await websocket.send_json({"event": "connected", "data": runtime.status()})
        while True:
            payload = await queue.get()
            await websocket.send_json({"event": "telemetry", "data": payload})
    except WebSocketDisconnect:
        pass
    finally:
        runtime.unsubscribe(queue)
