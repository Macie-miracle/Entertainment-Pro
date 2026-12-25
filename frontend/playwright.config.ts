import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

// Starts the real API, worker and web app on a throwaway database, with the real speech models.
const backend = path.join(__dirname, "../backend");
const python = process.env.VE_PYTHON ?? path.join(backend, ".venv/bin/python");
process.env.VE_DATA_DIR ??= mkdtempSync(path.join(tmpdir(), "vocal-e2e-"));
const env = {
  ...(process.env as Record<string, string>),
  VE_MODELS_DIR: process.env.VE_MODELS_DIR ?? path.join(backend, "data/models"),
};

export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: "list",
  use: { baseURL: "http://127.0.0.1:3100", permissions: ["microphone", "clipboard-read", "clipboard-write"] },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"] },
      },
    },
  ],
  webServer: [
    {
      command: `${python} -m alembic upgrade head && ${python} -m uvicorn app.main:app --port 8100`,
      cwd: backend,
      env,
      url: "http://127.0.0.1:8100/api/health",
    },
    { command: `sleep 4; exec ${python} -m app.worker`, cwd: backend, env, wait: { stderr: /ready/ } },
    {
      command: "npm run build && npm run start -- --port 3100",
      env: { ...env, BACKEND_URL: "http://127.0.0.1:8100" },
      url: "http://127.0.0.1:3100/login",
      timeout: 180_000,
    },
  ],
});
