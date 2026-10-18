import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type Page } from "@playwright/test";

export const SCENARIOS = [
  "healthy",
  "degraded",
  "cost-spike",
  "quality-regression",
  "silent",
  "empty",
  "error",
] as const;
export const THEMES = ["light", "dark"] as const;
export const WIDTHS = [390, 768, 1280] as const;

/** Every test fails on any console error or warning (docs/UI_ARCHITECTURE.md Section 7). */
export const test = base.extend<{ consoleProblems: string[] }>({
  consoleProblems: [
    async ({ page }, use) => {
      const problems: string[] = [];
      page.on("console", (msg) => {
        if (msg.type() === "error" || msg.type() === "warning") problems.push(msg.text());
      });
      page.on("pageerror", (err) => problems.push(err.message));
      await use(problems);
      expect(problems, "console errors or warnings").toEqual([]);
    },
    { auto: true },
  ],
});
export { expect };

export async function open(page: Page, scenario: string, path = "/") {
  const sep = path.includes("?") ? "&" : "?";
  await page.goto(`${path}${sep}scenario=${scenario}`);
  await expect(page.locator("#main-heading")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}

export async function settle(page: Page) {
  // the answer (or the error/empty state) has replaced the skeleton
  await expect(page.locator("[aria-busy=true]")).toHaveCount(0);
}

/** Zero serious or critical axe violations (WCAG 2.2 AA). */
export async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  const bad = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(
    bad.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
    "serious or critical accessibility problems",
  ).toEqual([]);
}
