import { existsSync } from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const scriptDirectory = path.dirname(fileURLToPath(import.meta.url));
const desktopDirectory = path.resolve(scriptDirectory, "..");
const repositoryRoot = path.resolve(desktopDirectory, "..");
const host = "127.0.0.1";
const port = "8765";
const healthUrl = "http://" + host + ":" + port + "/health";

function pythonCommand() {
  if (process.env.MTB_PYTHON) {
    return { command: process.env.MTB_PYTHON, prefix: [] };
  }

  const virtualEnvironmentPython = path.join(
    repositoryRoot,
    ".venv",
    process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
  );
  if (existsSync(virtualEnvironmentPython)) {
    return { command: virtualEnvironmentPython, prefix: [] };
  }

  return {
    command: process.platform === "win32" ? "py" : "python3",
    prefix: process.platform === "win32" ? ["-3"] : [],
  };
}

const python = pythonCommand();
const backend = spawn(
  python.command,
  [...python.prefix, "-m", "app.launcher", "--host", host, "--port", port],
  {
    cwd: repositoryRoot,
    stdio: "inherit",
    env: {
      ...process.env,
      MTB_HOST: host,
      MTB_PORT: port,
      MTB_DATA_DIR: path.join(repositoryRoot, "data"),
    },
  },
);

let stopping = false;
let backendFailure = null;
let desktopProcess = null;

async function waitForBackend() {
  const deadline = Date.now() + 20_000;
  while (Date.now() < deadline) {
    if (backendFailure) {
      throw new Error("Не удалось запустить Python backend: " + backendFailure.message);
    }
    if (backend.exitCode !== null) {
      throw new Error("Python backend завершился с кодом " + backend.exitCode);
    }
    let response;
    try {
      response = await fetch(healthUrl);
    } catch {
      // The local API may need a moment to initialise.
    }

    if (response?.ok) {
      const health = await response.json().catch(() => null);
      if (health?.ok === true && health?.service === "motor-test-bench") return;
      throw new Error("Порт 8765 занят другим локальным сервисом");
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  throw new Error("Python backend не ответил на /health за 20 секунд");
}

function stopBackend() {
  if (stopping) return;
  stopping = true;
  if (backend.exitCode === null) backend.kill();
}

function stopDesktop() {
  if (!desktopProcess || desktopProcess.exitCode !== null) return;

  if (process.platform === "win32" && desktopProcess.pid) {
    const killer = spawn(
      "taskkill",
      ["/PID", String(desktopProcess.pid), "/T", "/F"],
      { stdio: "ignore", windowsHide: true },
    );
    killer.on("error", () => desktopProcess?.kill());
    return;
  }

  desktopProcess.kill();
}

function stopAll() {
  stopDesktop();
  stopBackend();
}

process.on("SIGINT", stopAll);
process.on("SIGTERM", stopAll);
backend.on("error", (error) => {
  backendFailure = error;
  console.error("Не удалось запустить Python backend:", error);
  stopDesktop();
  process.exitCode = 1;
});

backend.on("exit", (code, signal) => {
  if (stopping) return;
  const detail = signal ? "signal " + signal : "code " + code;
  console.error("Python backend неожиданно завершился (" + detail + ")");
  stopDesktop();
  process.exitCode = code ?? 1;
});

try {
  await waitForBackend();
  console.log("Motor Test Bench API доступен: " + healthUrl);

  const isWindows = process.platform === "win32";
  desktopProcess = spawn(
    isWindows ? "cmd.exe" : "npm",
    isWindows
      ? ["/d", "/s", "/c", "npm run tauri -- dev"]
      : ["run", "tauri", "--", "dev"],
    {
      cwd: desktopDirectory,
      stdio: "inherit",
      env: { ...process.env, VITE_API_BASE_URL: "http://" + host + ":" + port },
    },
  );

  desktopProcess.on("exit", (code) => {
    stopBackend();
    process.exitCode = code ?? 0;
  });
  desktopProcess.on("error", (error) => {
    console.error("Не удалось запустить Tauri:", error);
    stopBackend();
    process.exitCode = 1;
  });
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  stopBackend();
  process.exitCode = 1;
}
