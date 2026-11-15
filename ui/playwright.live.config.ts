import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

// Live first-run test (phase U1): the real llmops server on an EMPTY database (SQLite, a fresh file per run)
// serving the real UI build. Run with `npm run e2e:live`; needs the server installed (`pip install -e ".[server]"`).
const PORT = 8799;
const DB = join(tmpdir(), `llmops-live-${Date.now()}.db`).replace(/\\/g, "/");
export const LIVE_KEY = "live-test-key-0123456789";
const python = process.env.LLMOPS_PYTHON ?? "python";

export default defineConfig({
  testDir: "e2e-live",
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
    timezoneId: "UTC",
    locale: "en-US",
    // Same as the mocked specs: screens rise in with a fade (global.css), and axe reads the colour of
    // text that is half faded in. Reduced motion puts every block in place at once.
    reducedMotion: "reduce",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npm run build -- --outDir dist-live && ${python} -m uvicorn llmops_server.main:app --host 127.0.0.1 --port ${PORT}`,
    cwd: ".",
    url: `http://127.0.0.1:${PORT}/healthz`,
    reuseExistingServer: false,
    timeout: 180_000,
    env: {
      LLMOPS_DB_URL: `sqlite:///${DB}`,
      LLMOPS_API_KEY: LIVE_KEY,
      LLMOPS_UI_DIR: "dist-live",
      LLMOPS_LOKI_URL: "",
      LLMOPS_RETENTION_INTERVAL_S: "0",
    },
  },
});
