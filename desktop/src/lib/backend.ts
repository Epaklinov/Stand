import { isTauri } from "@tauri-apps/api/core";
import { appDataDir } from "@tauri-apps/api/path";
import { Command } from "@tauri-apps/plugin-shell";

export type BackendCleanup = () => Promise<void>;

function notifyBackendExit(message: string): void {
  window.dispatchEvent(
    new CustomEvent("mtb-backend-exit", { detail: { message } }),
  );
}

export async function startPackagedBackend(): Promise<BackendCleanup> {
  if (!isTauri() || import.meta.env.DEV) {
    return async () => undefined;
  }

  const dataDirectory = await appDataDir();
  const command = Command.sidecar("binaries/mtb-backend", [], {
    env: {
      MTB_HOST: "127.0.0.1",
      MTB_PORT: "8765",
      MTB_DATA_DIR: dataDirectory,
      MTB_LOG_LEVEL: "warning",
    },
  });
  let stopped = false;

  command.on("close", (event) => {
    if (!stopped) {
      notifyBackendExit(
        `Локальный Python backend завершился (code=${event.code ?? "null"}, signal=${event.signal ?? "none"})`,
      );
    }
  });
  command.on("error", (error) => {
    if (!stopped) {
      notifyBackendExit(`Ошибка процесса Python backend: ${String(error)}`);
    }
  });

  const child = await command.spawn();

  const cleanup = async () => {
    if (stopped) return;
    stopped = true;
    command.removeAllListeners("close");
    command.removeAllListeners("error");
    try {
      await child.kill();
    } catch {
      // The process may already have exited during application shutdown.
    }
  };

  window.addEventListener("beforeunload", () => void cleanup(), { once: true });
  return cleanup;
}
