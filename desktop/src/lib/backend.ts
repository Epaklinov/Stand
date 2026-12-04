import { isTauri } from "@tauri-apps/api/core";
import { appDataDir } from "@tauri-apps/api/path";
import { Command } from "@tauri-apps/plugin-shell";

export type BackendCleanup = () => Promise<void>;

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
  const child = await command.spawn();
  let stopped = false;

  const cleanup = async () => {
    if (stopped) return;
    stopped = true;
    try {
      await child.kill();
    } catch {
      // The process may already have exited during application shutdown.
    }
  };

  window.addEventListener("beforeunload", () => void cleanup(), { once: true });
  return cleanup;
}
