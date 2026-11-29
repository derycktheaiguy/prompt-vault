import { defineConfig, devices } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

// Point PV_E2E_URL at a running stack (for example https://localhost:8443 from
// `docker compose up`). Without it, Playwright starts the API on a throwaway
// SQLite database plus the Vite dev server, so the suite runs without Docker.
const externalUrl = process.env.PV_E2E_URL;
const scratch = externalUrl ? "" : mkdtempSync(join(tmpdir(), "pv-e2e-"));
const python = process.env.PV_E2E_PYTHON || "python3";
const apiPort = process.env.PV_E2E_API_PORT || "8765";

export default defineConfig({
  testDir: "./tests",
  timeout: 60_000,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: externalUrl || "http://localhost:5173",
    ignoreHTTPSErrors: true, // Caddy serves a locally issued certificate
    permissions: ["clipboard-read", "clipboard-write"],
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: externalUrl
    ? undefined
    : [
        {
          command: `${python} -m uvicorn app.main:app --host 127.0.0.1 --port ${apiPort}`,
          cwd: "../api",
          url: `http://127.0.0.1:${apiPort}/api/health`,
          reuseExistingServer: false,
          timeout: 60_000,
          env: {
            DATABASE_URL: `sqlite:///${join(scratch, "e2e.db")}`,
            MASTER_KEY_FILE: join(scratch, "master.key"),
            SECURE_COOKIES: "false",
          },
        },
        {
          command: "npm run dev -- --host 127.0.0.1 --strictPort",
          url: "http://localhost:5173",
          reuseExistingServer: false,
          timeout: 60_000,
          env: { PV_API_TARGET: `http://127.0.0.1:${apiPort}` },
        },
      ],
});
