import { defineConfig, devices } from "@playwright/test";

// Guard replay corpus (G2): real Chromium sessions (scripted and human-like) against the real guard.js.
// No server: pages and the beacon endpoint are answered by page.route. Output: e2e-guard/out/corpus.json.
export default defineConfig({
  testDir: "e2e-guard",
  workers: 1,
  retries: 0,
  timeout: 600_000,
  reporter: [["list"]],
  use: { timezoneId: "UTC", locale: "en-US" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
