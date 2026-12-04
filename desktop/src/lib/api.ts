import { invoke, isTauri } from "@tauri-apps/api/core";
import { save } from "@tauri-apps/plugin-dialog";
import type {
  BenchStatus,
  ConnectRequest,
  SerialPortList,
  SessionFilesResponse,
  TestStartRequest,
} from "../types";

export const API_BASE =
  import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8765";

export const WEBSOCKET_URL = API_BASE.replace(/^http/, "ws") + "/ws";

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: {
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new Error("Локальный сервис стенда недоступен");
  }

  const contentType = response.headers.get("content-type") ?? "";
  const payload = contentType.includes("application/json")
    ? await response.json()
    : null;

  if (!response.ok) {
    const detail =
      payload && typeof payload.detail === "string"
        ? payload.detail
        : `HTTP ${response.status}`;
    throw new Error(detail);
  }

  return payload as T;
}

export const getStatus = () => apiRequest<BenchStatus>("/status");

export const getPorts = () => apiRequest<SerialPortList>("/ports");

export const getSessionFiles = () =>
  apiRequest<SessionFilesResponse>("/files");

export const connectDevice = (request: ConnectRequest) =>
  apiRequest<BenchStatus>("/connect", {
    method: "POST",
    body: JSON.stringify(request),
  });

export const disconnectDevice = () =>
  apiRequest<BenchStatus>("/disconnect", { method: "POST" });

export const setThrottle = (value: number) =>
  apiRequest<BenchStatus>("/throttle", {
    method: "POST",
    body: JSON.stringify({ value }),
  });

export const stopBench = () =>
  apiRequest<BenchStatus>("/stop", { method: "POST" });

export const tareBench = () =>
  apiRequest<BenchStatus>("/tare", { method: "POST" });

export const calibrateBench = (known_grams: number) =>
  apiRequest<BenchStatus>("/calibrate", {
    method: "POST",
    body: JSON.stringify({ known_grams }),
  });

export const startTest = (request: TestStartRequest) =>
  apiRequest<BenchStatus>("/test/start", {
    method: "POST",
    body: JSON.stringify(request),
  });

export const abortTest = () =>
  apiRequest<BenchStatus>("/test/abort", { method: "POST" });

export async function downloadSessionFile(
  filename: string,
  format: "csv" | "xlsx",
): Promise<string | null> {
  const suggestedName =
    format === "xlsx" ? filename.replace(/\.csv$/i, ".xlsx") : filename;

  if (isTauri()) {
    const path = await save({
      title: "Сохранить результат испытания",
      defaultPath: suggestedName,
      filters: [
        {
          name: format === "xlsx" ? "Excel Workbook" : "CSV",
          extensions: [format],
        },
      ],
    });
    if (!path) return null;

    // The Rust command streams the file from the loopback API. Large logs never
    // travel through the WebView IPC bridge as JSON byte arrays.
    await invoke<void>("save_session_export", { path, filename, format });
    return path;
  }

  const safeName = encodeURIComponent(filename);
  const suffix = format === "xlsx" ? "/xlsx" : "";
  const response = await fetch(`${API_BASE}/files/${safeName}${suffix}`);
  if (!response.ok) {
    throw new Error(`Не удалось получить файл: HTTP ${response.status}`);
  }

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = suggestedName;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  return suggestedName;
}
