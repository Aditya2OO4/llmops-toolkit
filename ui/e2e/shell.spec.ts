import { expect, expectAccessible, open, SCENARIOS, settle, test, THEMES, WIDTHS } from "./helpers";

const ANSWERS: Record<(typeof SCENARIOS)[number], RegExp> = {
  healthy: /^Everything looks healthy\.$/,
  degraded: /^job-hunter is having a problem right now\.$/,
  "cost-spike": /^1 thing needs your attention\.$/,
  "quality-regression": /^1 thing needs your attention\.$/,
  silent: /^job-hunter went quiet 47 minutes ago\.$/,
  empty: /./, // goes to Setup, checked below
  error: /./, // error state, checked below
};

for (const scenario of SCENARIOS) {
  test(`overview answers first: ${scenario}`, async ({ page }) => {
    await open(page, scenario);
    await settle(page);
    if (scenario === "empty") {
      await expect(page).toHaveURL(/\/setup/);
      await expect(page.locator("#main-heading")).toHaveText("Is my app connected?");
      // a fresh install gets next steps, not a link that loops back to this page
      await expect(page.getByText("Waiting for your first request...")).toBeVisible();
      await expect(page.getByRole("link", { name: "Open overview" })).toHaveCount(0);
      await expect(page.locator("nav a[aria-current=page]:not(:has-text('Setup'))")).toHaveCount(0);
      return;
    }
    await expect(page.locator("#main-heading")).toHaveText("Is my app OK right now?");
    if (scenario === "error") {
      await expect(page.getByRole("alert")).toContainText("Can't reach the llmops server");
      await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
      await expect(page.locator("nav a[aria-current=page]")).toHaveCount(0); // nothing falsely "current"
      return;
    }
    await expect(page.locator("[data-level] > p").first()).toHaveText(ANSWERS[scenario]);
  });

  for (const theme of THEMES) {
    for (const width of WIDTHS) {
      test(`accessible: ${scenario} ${theme} ${width}`, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await open(page, scenario);
        await settle(page);
        await expectAccessible(page);
      });
    }
  }
}

test("skip link and focus on navigation", async ({ page }) => {
  await open(page, "healthy");
  await settle(page);
  await page.keyboard.press("Tab");
  const skip = page.getByRole("link", { name: "Skip to content" });
  await expect(skip).toBeFocused();
  await expect(skip).toBeInViewport();
  await page.getByRole("link", { name: "Quality" }).first().click(); // still a placeholder with "Open overview"
  await expect(page.locator("#main-heading")).toHaveText("Did my last change make answers better or worse?");
  await expect(page.locator("#main-heading")).toBeFocused();
  await page.getByRole("link", { name: "Open overview" }).click();
  await expect(page).toHaveURL(/\/apps\/job-hunter$/);
});

test("range lives in the URL and survives navigation", async ({ page }) => {
  await open(page, "healthy");
  await settle(page);
  await page.getByRole("button", { name: "Last 7 days" }).click();
  await expect(page).toHaveURL(/range=7d/);
  await expect(page.getByText(/in the last 7 days\./)).toBeVisible();
  await page.getByRole("link", { name: "Requests" }).first().click();
  await expect(page).toHaveURL(/\/apps\/job-hunter\/requests\?range=7d/);
});

test("switching app opens its overview", async ({ page }) => {
  await open(page, "healthy");
  await settle(page);
  await page.getByLabel("App", { exact: true }).selectOption("research-agent");
  await expect(page).toHaveURL(/\/apps\/research-agent/);
  await expect(page.getByText(/research-agent handled 310 requests/)).toBeVisible();
});

test("theme choice is remembered", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await open(page, "healthy");
  await page.getByRole("button", { name: "Use dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("button", { name: "Use light theme" })).toBeVisible();
});

test("phones get a tab bar with More, and no sideways scrolling at 320 px", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await open(page, "degraded");
  await settle(page);
  const tabs = page.locator("nav").filter({ has: page.getByRole("button", { name: "More" }) });
  await expect(tabs).toBeVisible();
  await expect(tabs.getByRole("link")).toHaveCount(4);
  await tabs.getByRole("button", { name: "More" }).click();
  await expect(page.getByRole("link", { name: "Quality" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Advanced" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("link", { name: "Quality" })).toBeHidden();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

for (const scenario of ["healthy", "degraded"]) {
  test(`200% text size keeps everything on screen: ${scenario}`, async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await open(page, scenario);
    await settle(page);
    const before = await page.locator("[data-level] > p").first().evaluate((el) => getComputedStyle(el).fontSize);
    await page.addStyleTag({ content: "html { font-size: 200%; }" }); // the reader's text-size setting
    const after = await page.locator("[data-level] > p").first().evaluate((el) => getComputedStyle(el).fontSize);
    expect(parseFloat(after)).toBeCloseTo(parseFloat(before) * 2, 0);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });

  test(`200% browser zoom (1280 px window = 640 px of space): ${scenario}`, async ({ page }) => {
    await page.setViewportSize({ width: 640, height: 450 });
    await open(page, scenario);
    await settle(page);
    await expect(page.locator("[data-level] > p").first()).toBeInViewport();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("unknown address offers a way back", async ({ page }) => {
  await open(page, "healthy", "/no/such/page");
  await expect(page.locator("#main-heading")).toHaveText("There is nothing at this address.");
  await page.getByRole("link", { name: "Open overview" }).click();
  await expect(page).toHaveURL(/\/apps\/job-hunter/);
});
