// Screenshots for review: shots/<screen>-<scenario>-<theme>-<width>.png (CI artifact `ui-screenshots`).
import { open, SCENARIOS, settle, test, THEMES, WIDTHS } from "./helpers";

// Setup has four states: waiting (empty), checks after a minute (setup-late), connected (healthy), unreachable (error).
const SCREENS: { name: string; path: string; scenarios: readonly string[]; lateMs?: number }[] = [
  { name: "overview", path: "/", scenarios: SCENARIOS.filter((s) => s !== "empty") },
  { name: "overview-new-app", path: "/apps/research-agent", scenarios: ["healthy"] },
  { name: "setup", path: "/setup", scenarios: ["empty", "healthy", "error"] },
  { name: "setup-late", path: "/setup", scenarios: ["empty"], lateMs: 61_000 },
  { name: "attention", path: "/apps/job-hunter/attention", scenarios: ["healthy", "degraded", "cost-spike", "quality-regression", "silent", "error", "unusual-visitors"] },
  { name: "attention-resolved", path: "/apps/job-hunter/attention?tab=resolved", scenarios: ["degraded"] },
  { name: "requests", path: "/apps/job-hunter/requests", scenarios: ["healthy", "degraded", "error"] },
  { name: "requests-slowest", path: "/apps/job-hunter/requests?tab=slowest", scenarios: ["degraded"] },
  { name: "story", path: "/requests/4bf92f3577b34da6a3ce929d0e0e4736", scenarios: ["healthy"] },
  { name: "map", path: "/apps/job-hunter/map", scenarios: ["healthy", "degraded", "error"] },
  { name: "map-big", path: "/apps/job-hunter/map?map=big", scenarios: ["healthy"] },
  { name: "ai", path: "/apps/job-hunter/ai", scenarios: ["healthy", "cost-spike", "error"] },
  { name: "ai-new-app", path: "/apps/research-agent/ai", scenarios: ["healthy"] },
  { name: "quality", path: "/apps/job-hunter/quality", scenarios: ["healthy", "quality-regression", "cost-spike", "error"] },
  { name: "quality-none", path: "/apps/research-agent/quality", scenarios: ["healthy"] },
  { name: "alerts", path: "/apps/job-hunter/alerts", scenarios: ["unusual-visitors", "error"] },
  { name: "advanced", path: "/advanced", scenarios: ["healthy", "cost-spike", "degraded", "error"] },
  { name: "login", path: "/login", scenarios: ["healthy"] },
];

for (const screen of SCREENS) {
  for (const scenario of screen.scenarios) {
    for (const theme of THEMES) {
      for (const width of [320, ...WIDTHS]) {
        test(`shot ${screen.name}-${scenario}-${theme}-${width} @shots`, async ({ page }) => {
          await page.setViewportSize({ width, height: 900 });
          await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
          if (screen.lateMs) await page.clock.install();
          await open(page, scenario, screen.path);
          await settle(page);
          if (screen.lateMs) {
            await page.clock.fastForward(screen.lateMs);
            await page.getByText("Things to check").waitFor();
          }
          await page.screenshot({
            path: `shots/${screen.name}-${scenario}-${theme}-${width}.png`,
            fullPage: true,
          });
        });
      }
    }
  }
}
