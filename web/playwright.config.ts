import { defineConfig, devices } from "@playwright/test";
import { API_ENV, API_PORT, WEB_PORT } from "./e2e/env";

export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  fullyParallel: false, // one shared stack and outbox
  workers: 1,
  timeout: 120_000,
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "./e2e/start-api.sh",
      url: `http://localhost:${API_PORT}/health`,
      env: { ...API_ENV, API_PORT: String(API_PORT) },
      reuseExistingServer: false,
      timeout: 120_000,
      stdout: "ignore",
      stderr: "pipe",
    },
    {
      // --bypass-lock: Vite refuses a second dev server per project, but this one has its own
      // port and API, so it can safely run next to `make dev`.
      command: "npm run dev -- --bypass-lock",
      url: `http://localhost:${WEB_PORT}`,
      env: { SYLLABI_API_URL: `http://localhost:${API_PORT}`, SYLLABI_WEB_PORT: String(WEB_PORT) },
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
