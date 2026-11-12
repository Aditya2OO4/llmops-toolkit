// U7 acceptance across the whole product: axe on every screen x scenario x theme (every fold
// open, no sideways scroll), and 200% text size / 200% browser zoom on every screen.
// Console errors fail every test (helpers.ts).
import { expect, expectAccessible, open, SCENARIOS, settle, test, THEMES } from "./helpers";

export const SCREENS = {
  overview: "/apps/job-hunter",
  attention: "/apps/job-hunter/attention",
  requests: "/apps/job-hunter/requests",
  story: "/requests/4bf92f3577b34da6a3ce929d0e0e4736",
  map: "/apps/job-hunter/map",
  ai: "/apps/job-hunter/ai",
  quality: "/apps/job-hunter/quality",
  alerts: "/apps/job-hunter/alerts",
  setup: "/setup",
  advanced: "/advanced",
} as const;

for (const [name, path] of Object.entries(SCREENS)) {
  for (const scenario of SCENARIOS) {
    for (const theme of THEMES) {
      test(`axe ${name} ${scenario} ${theme}`, async ({ page }) => {
        test.slow(); // every fold opened plus a full axe run; 112 of these share the workers
        await page.setViewportSize({ width: 1280, height: 900 });
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await open(page, scenario, path);
        await settle(page);
        for (const summary of await page.locator("summary").all()) await summary.click();
        await expectAccessible(page);
        await expect(page.locator("html")).toHaveJSProperty("scrollWidth", 1280);
      });
    }
  }

  test(`200% text size: ${name}`, async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await open(page, "healthy", path);
    await settle(page);
    await page.addStyleTag({ content: "html { font-size: 200%; }" }); // the reader's text-size setting
    await expect(page.locator("#main-heading")).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });

  test(`200% browser zoom (640 px of space): ${name}`, async ({ page }) => {
    await page.setViewportSize({ width: 640, height: 450 });
    await open(page, "healthy", path);
    await settle(page);
    await expect(page.locator("#main-heading")).toBeInViewport();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("reduced motion: every animation and transition takes 0 ms", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page, "healthy", SCREENS.overview);
  await settle(page);
  const moving = await page.evaluate(() =>
    [...document.querySelectorAll("*")]
      .map((el) => getComputedStyle(el))
      .filter((s) => parseFloat(s.animationDuration) > 0 || parseFloat(s.transitionDuration) > 0).length,
  );
  expect(moving).toBe(0);
});
