import { defineConfig, devices } from "@playwright/test";
import { existsSync, readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

/**
 * End-to-end tests run the real API against a dedicated PostgreSQL database (E2E_DATABASE_URL, or
 * backend/.e2e-db-url locally). The server command resets it and loads the full synthetic dataset
 * (seed 42), so the figures asserted here are the same as in docs/sample-report.md.
 */
export const backendDir = path.resolve(import.meta.dirname, "../backend");
export const python =
  process.env.E2E_PYTHON ??
  path.join(backendDir, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
const urlFile = path.join(backendDir, ".e2e-db-url");
export const databaseUrl =
  process.env.E2E_DATABASE_URL ?? (existsSync(urlFile) ? readFileSync(urlFile, "utf8").trim() : "");
export const rawDir = path.join(os.tmpdir(), "opsdash-e2e-raw");

if (!databaseUrl || !/_e2e$/.test(databaseUrl.split("/").pop() ?? "")) {
  throw new Error("Set E2E_DATABASE_URL to a dedicated database whose name ends in _e2e.");
}

export const backendEnv = {
  DATABASE_URL: databaseUrl,
  READER_DATABASE_URL: "",
  STALE_AFTER_HOURS: "24",
  CORS_ORIGINS: '["http://localhost:5173"]',
};

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:5173", trace: "retain-on-failure", acceptDownloads: true },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } }, grepInvert: /@mobile|@failure/ },
    { name: "mobile", use: { ...devices["Pixel 7"] }, grep: /@mobile/ },
    // Leaves a failed run behind, so it runs after everything else.
    { name: "failure", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } }, grep: /@failure/, dependencies: ["desktop", "mobile"] },
  ],
  webServer: [
    {
      command: `"${python}" -m opsdash.cli reset-db --yes && "${python}" -m opsdash.cli run --data-dir "${rawDir}" && "${python}" -m uvicorn opsdash.api:app --port 8000`,
      cwd: backendDir,
      url: "http://localhost:8000/api/v1/health",
      env: backendEnv,
      reuseExistingServer: false,
      timeout: 240_000,
    },
    { command: "npm run dev -- --strictPort", url: "http://localhost:5173", reuseExistingServer: false, timeout: 60_000 },
  ],
});
