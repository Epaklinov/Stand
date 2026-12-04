import { useCallback, useEffect, useRef, useState } from "react";
import {
  abortTest as apiAbortTest,
  apiRequest,
  calibrateBench as apiCalibrate,
  connectDevice as apiConnect,
  disconnectDevice as apiDisconnect,
  downloadSessionFile,
  getPorts,
  getSessionFiles,
  getStatus,
  setThrottle as apiSetThrottle,
  startTest as apiStartTest,
  stopBench as apiStop,
  tareBench as apiTare,
  WEBSOCKET_URL,
} from "../lib/api";
import { startPackagedBackend, type BackendCleanup } from "../lib/backend";
import type {
  BenchStatus,
  ConnectRequest,
  SerialPortInfo,
  SessionFile,
  SystemEvent,
  Telemetry,
  TestStartRequest,
} from "../types";

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function useBench() {
  const [backendReady, setBackendReady] = useState(false);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [status, setStatus] = useState<BenchStatus | null>(null);
  const [telemetry, setTelemetry] = useState<Telemetry | null>(null);
  const [ports, setPorts] = useState<SerialPortInfo[]>([]);
  const [portsAvailable, setPortsAvailable] = useState(true);
  const [files, setFiles] = useState<SessionFile[]>([]);
  const [events, setEvents] = useState<SystemEvent[]>([]);
  const [socketConnected, setSocketConnected] = useState(false);
  const eventSequence = useRef(0);
  const lastSafetyMessage = useRef<string | null>(null);
  const previousActiveTestId = useRef<string | null>(null);


  const addEvent = useCallback(
    (message: string, kind: SystemEvent["kind"] = "info") => {
      eventSequence.current += 1;
      const event: SystemEvent = {
        id: eventSequence.current,
        time: new Date().toLocaleTimeString("ru-RU", { hour12: false }),
        message,
        kind,
      };
      setEvents((current) => [event, ...current].slice(0, 40));
    },
    [],
  );

  const applyStatus = useCallback((next: BenchStatus) => {
    setStatus(next);
    setTelemetry(next.telemetry);
  }, []);

  const refreshPorts = useCallback(async () => {
    const result = await getPorts();
    setPortsAvailable(result.available);
    setPorts(result.ports);
    if (!result.available && result.install_hint) {
      addEvent(result.install_hint, "warn");
    }
    return result.ports;
  }, [addEvent]);

  const refreshFiles = useCallback(async () => {
    const result = await getSessionFiles();
    setFiles(result.files);
    return result.files;
  }, []);

  useEffect(() => {
    const activeId = status?.active_test_id ?? null;
    const previousId = previousActiveTestId.current;
    previousActiveTestId.current = activeId;

    if (previousId && !activeId && status) {
      void refreshFiles();
      if (status.state === "completed") {
        addEvent("Сценарий испытания завершён", "success");
      } else if (status.state === "error") {
        addEvent(status.last_error ?? "Сценарий завершился с ошибкой", "error");
      }
    }
  }, [status?.active_test_id, status?.state, status?.last_error, refreshFiles, addEvent]);

  // In a packaged Tauri build, start the bundled Python service as a sidecar.
  // The desktop:dev script starts the same service before launching Tauri.
  useEffect(() => {
    let disposed = false;
    let cleanupBackend: BackendCleanup | undefined;

    const onBackendExit = (event: Event) => {
      const detail = (event as CustomEvent<{ message: string }>).detail;
      const message = detail?.message ?? "Локальный Python backend завершился";
      setBackendReady(false);
      setBackendError(message);
      addEvent(message, "error");
    };
    window.addEventListener("mtb-backend-exit", onBackendExit);

    const boot = async () => {
      try {
        cleanupBackend = await startPackagedBackend();
        if (disposed) {
          await cleanupBackend();
          cleanupBackend = undefined;
          return;
        }
        const deadline = Date.now() + 20_000;
        let lastError: unknown = null;

        while (!disposed && Date.now() < deadline) {
          try {
            const health = await apiRequest<{ ok: boolean; service: string }>("/health");
            if (!health.ok || health.service !== "motor-test-bench") {
              throw new Error("Порт 8765 занят другим локальным сервисом");
            }
            if (disposed) {
              await cleanupBackend?.();
              return;
            }
            setBackendReady(true);
            setBackendError(null);
            addEvent("Локальный сервис стенда запущен", "success");
            return;
          } catch (error) {
            lastError = error;
            await sleep(350);
          }
        }

        if (!disposed) {
          throw lastError instanceof Error
            ? lastError
            : new Error("Сервис не ответил за отведённое время");
        }
      } catch (error) {
        const failedCleanup = cleanupBackend;
        cleanupBackend = undefined;
        if (failedCleanup) {
          await failedCleanup();
        }
        if (!disposed) {
          const message =
            error instanceof Error ? error.message : "Не удалось запустить backend";
          setBackendError(message);
          addEvent(message, "error");
        }
      }
    };

    void boot();
    return () => {
      disposed = true;
      window.removeEventListener("mtb-backend-exit", onBackendExit);
      if (cleanupBackend) void cleanupBackend();
    };
  }, [addEvent]);

  // Initial state, port list, session list and a reconnecting telemetry stream.
  useEffect(() => {
    if (!backendReady) return;

    let disposed = false;
    let socket: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let retryDelay = 800;

    const loadInitialData = async () => {
      try {
        const initial = await getStatus();
        if (!disposed) applyStatus(initial);
      } catch (error) {
        if (!disposed) {
          addEvent(
            error instanceof Error ? error.message : "Не удалось получить состояние",
            "error",
          );
        }
      }
      try {
        await refreshPorts();
      } catch (error) {
        if (!disposed) addEvent(String(error), "warn");
      }
      try {
        await refreshFiles();
      } catch (error) {
        if (!disposed) addEvent(String(error), "warn");
      }
    };

    const openSocket = () => {
      if (disposed) return;
      socket = new WebSocket(WEBSOCKET_URL);

      socket.onopen = () => {
        if (disposed) return;
        retryDelay = 800;
        setSocketConnected(true);
      };

      socket.onmessage = (event) => {
        if (disposed) return;
        try {
          const message = JSON.parse(event.data) as {
            event: string;
            data: BenchStatus | Telemetry;
          };

          if (message.event === "connected") {
            applyStatus(message.data as BenchStatus);
            return;
          }

          if (message.event === "telemetry") {
            const sample = message.data as Telemetry;
            setTelemetry(sample);
            setStatus((current) =>
              current
                ? {
                    ...current,
                    connected: sample.connected,
                    state: sample.state,
                    control_enabled: sample.control_enabled,
                    stop_enabled: sample.stop_enabled,
                    telemetry: sample,
                  }
                : current,
            );
            if (
              sample.safety_message &&
              sample.safety_message !== lastSafetyMessage.current
            ) {
              addEvent(sample.safety_message, "error");
            }
            lastSafetyMessage.current = sample.safety_message;
          }
        } catch {
          addEvent("Получено некорректное сообщение телеметрии", "warn");
        }
      };

      socket.onerror = () => {
        if (!disposed) setSocketConnected(false);
      };

      socket.onclose = () => {
        if (!disposed) {
          setSocketConnected(false);
          retryTimer = setTimeout(openSocket, retryDelay);
          retryDelay = Math.min(Math.round(retryDelay * 1.7), 8_000);
        }
      };
    };

    void loadInitialData();
    openSocket();

    // Telemetry frames do not contain active_test_id. Poll the compact status
    // endpoint once per second so a completed profile releases operator controls.
    const statusTimer = window.setInterval(() => {
      void getStatus()
        .then((latest) => {
          if (!disposed) applyStatus(latest);
        })
        .catch(() => {
          // The WebSocket reconnect path reports stream loss; keep polling quietly.
        });
    }, 1000);

    return () => {
      disposed = true;
      window.clearInterval(statusTimer);
      if (retryTimer) clearTimeout(retryTimer);
      socket?.close();
    };
  }, [backendReady, addEvent, applyStatus, refreshFiles, refreshPorts]);

  const connect = useCallback(
    async (request: ConnectRequest) => {
      const next = await apiConnect(request);
      applyStatus(next);
      addEvent(
        request.mode === "serial"
          ? `Подключён контроллер ${request.port ?? ""} · режим чтения`
          : "Подключён симулятор",
        "success",
      );
      return next;
    },
    [addEvent, applyStatus],
  );

  const disconnect = useCallback(async () => {
    const next = await apiDisconnect();
    applyStatus(next);
    addEvent(
      next.state === "error"
        ? next.last_error ?? "Отключение завершилось с ошибкой STOP"
        : "Устройство отключено",
      next.state === "error" ? "error" : "info",
    );
    return next;
  }, [addEvent, applyStatus]);

  const setThrottle = useCallback(
    async (value: number) => {
      const next = await apiSetThrottle(value);
      applyStatus(next);
      return next;
    },
    [applyStatus],
  );

  const stop = useCallback(async () => {
    const next = await apiStop();
    applyStatus(next);
    addEvent(
      next.state === "error"
        ? next.last_error ?? "Контроллер не подтвердил STOP"
        : "STOP подтверждён",
      next.state === "error" ? "error" : "warn",
    );
    await refreshFiles();
    return next;
  }, [addEvent, applyStatus, refreshFiles]);

  const start = useCallback(
    async (request: TestStartRequest) => {
      const next = await apiStartTest(request);
      applyStatus(next);
      addEvent(`Запущен сценарий ${request.mode.toUpperCase()}`, "success");
      return next;
    },
    [addEvent, applyStatus],
  );

  const abort = useCallback(async () => {
    const next = await apiAbortTest();
    applyStatus(next);
    addEvent("Испытание прервано оператором", "warn");
    await refreshFiles();
    return next;
  }, [addEvent, applyStatus, refreshFiles]);

  const tare = useCallback(async () => {
    const next = await apiTare();
    applyStatus(next);
    addEvent("Тарирование выполнено", "success");
    return next;
  }, [addEvent, applyStatus]);

  const calibrate = useCallback(
    async (knownGrams: number) => {
      const next = await apiCalibrate(knownGrams);
      applyStatus(next);
      addEvent(`Калибровка симулятора: ${knownGrams} г`, "success");
      return next;
    },
    [addEvent, applyStatus],
  );

  const download = useCallback(
    async (filename: string, format: "csv" | "xlsx") => {
      const path = await downloadSessionFile(filename, format);
      if (path) {
        addEvent(`Файл сохранён: ${path}`, "success");
      }
    },
    [addEvent],
  );


  return {
    backendReady,
    backendError,
    status,
    telemetry,
    ports,
    portsAvailable,
    files,
    events,
    socketConnected,
    addEvent,
    refreshPorts,
    refreshFiles,
    connect,
    disconnect,
    setThrottle,
    stop,
    start,
    abort,
    tare,
    calibrate,
    download,
  };
}
