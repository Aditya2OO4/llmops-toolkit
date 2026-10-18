// Screenshots for review: shots/<screen>-<scenario>-<theme>-<width>.png (CI artifact `ui-screenshots`).
import { open, SCENARIOS, settle, test, THEMES, WIDTHS } from "./helpers";

const SCREENS: { name: string; path: string; scenarios: readonly string[] }[] = [
  { name: "overview", path: "/", scenarios: SCENARIOS.filter((s) => s !== "empty") },
  { name: "setup", path: "/", scenarios: ["empty"] },
  { name: "building", path: "/apps/job-hunter/ai", scenarios: ["healthy"] },
];

for (const screen of SCREENS) {
  for (const scenario of screen.scenarios) {
    for (const theme of THEMES) {
      for (const width of WIDTHS) {
        test(`shot ${screen.name}-${scenario}-${theme}-${width} @shots`, async ({ page }) => {
          await page.setViewportSize({ width, height: 900 });
          await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
          await open(page, scenario, screen.path);
          await settle(page);
          await page.screenshot({
            path: `shots/${screen.name}-${scenario}-${theme}-${width}.png`,
            fullPage: true,
          });
        });
      }
    }
  }
}
