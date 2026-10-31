// U3 Needs attention: per scenario, the answer and the exact findings; snooze; resolved tab;
// links from Overview land on the finding; keyboard; axe in both themes at three widths.
import { expect, expectAccessible, open, settle, test, THEMES, WIDTHS } from "./helpers";

const PATH = "/apps/job-hunter/attention";

interface Expected {
  answer: string;
  detail: string;
  open: string[];
  snoozed: number;
  resolved: string[];
}

const EXPECTED: Record<string, Expected> = {
  healthy: {
    answer: "Nothing needs your attention right now.",
    detail: "We check job-hunter every minute. Anything that needs you will show up here.",
    open: [],
    snoozed: 0,
    resolved: ["3 of every 100 requests to /apply are failing"],
  },
  degraded: {
    answer: "2 things need your attention.",
    detail: "Start with: 12 of every 100 requests to /apply are failing",
    open: [
      "12 of every 100 requests to /apply are failing",
      "The slowest requests to /search now take about 9.8 s, usually 2.4 s",
    ],
    snoozed: 0,
    resolved: ["6 of every 100 background jobs are failing"],
  },
  "cost-spike": {
    answer: "1 thing needs your attention.",
    detail: "Start with: Your AI spend is 2.4 times higher than usual",
    open: ["Your AI spend is 2.4 times higher than usual"],
    snoozed: 1,
    resolved: [],
  },
  "quality-regression": {
    answer: "1 thing needs your attention.",
    detail: "Start with: Answers stick to the sources less since prompt version v4: 87 to 75",
    open: ["Answers stick to the sources less since prompt version v4: 87 to 75"],
    snoozed: 0,
    resolved: [],
  },
  silent: {
    answer: "1 thing needs your attention.",
    detail: "Start with: job-hunter has sent nothing for 47 minutes",
    open: ["job-hunter has sent nothing for 47 minutes"],
    snoozed: 0,
    resolved: [],
  },
  "unusual-visitors": {
    answer: "3 things need your attention.",
    detail: "Start with: A visitor reached /admin/users, a page that is usually private",
    open: [
      "A visitor reached /admin/users, a page that is usually private",
      "One visitor is sending many more requests than usual",
      "GPTBot visited 38 times in the last 24 hours",
    ],
    snoozed: 0,
    resolved: ["3 of every 100 requests to /apply are failing"],
  },
};

const titles = (page: import("@playwright/test").Page) =>
  page.locator('[role="tabpanel"] > ul article h3');

for (const [scenario, want] of Object.entries(EXPECTED)) {
  test(`attention answers first: ${scenario}`, async ({ page }) => {
    await open(page, scenario, PATH);
    await settle(page);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("What should I fix first?");
    await expect(page.getByText(want.answer, { exact: true })).toBeVisible();
    await expect(page.getByText(want.detail, { exact: false }).first()).toBeVisible();
    await expect(titles(page)).toHaveText(want.open);
    await expect(page.getByText(/^Snoozed \(\d+\)$/)).toHaveCount(want.snoozed ? 1 : 0);
    const badge = page.locator("nav").first().getByRole("link", { name: /Needs attention/ });
    await expect(badge).toHaveAccessibleName(
      want.open.length ? new RegExp(`${want.open.length} items? needs? your attention`) : "Needs attention",
    );
    await page.getByRole("tab", { name: "Resolved" }).click();
    await expect(page).toHaveURL(/tab=resolved/);
    if (want.resolved.length) await expect(titles(page)).toHaveText(want.resolved);
    else await expect(page.getByText("Nothing has been resolved in the last 90 days.")).toBeVisible();
  });
}

test("every finding explains how we decided, with its rule and numbers", async ({ page }) => {
  await open(page, "degraded", PATH);
  await settle(page);
  const item = page.getByRole("article", { name: "12 of every 100 requests to /apply are failing" });
  await expect(item.getByText(/Rule ERR-001/)).toBeHidden();
  await item.getByText("How we decided").click();
  await expect(item.getByText(/Failed requests to \/apply over the last 15 minutes \(12\.0%\)/)).toBeVisible();
  await expect(item.getByText(/Rule ERR-001\. Flags come from simple rules on recent data, not from AI\./)).toBeVisible();
  await expect(item.getByRole("link", { name: "See failed requests" })).toHaveAttribute(
    "href",
    "/apps/job-hunter/requests?tab=failed&route=%2Fapply",
  );
});

test("snooze hides a finding for 24 hours, everywhere", async ({ page }) => {
  await open(page, "degraded", PATH);
  await settle(page);
  const first = page.getByRole("article", { name: "12 of every 100 requests to /apply are failing" });
  await first.getByRole("button", { name: "Snooze for 24 hours" }).click();
  await expect(page.getByText("1 thing needs your attention.", { exact: true })).toBeVisible();
  await expect(page.getByText("Snoozed (1)")).toBeVisible();
  await expect(page.locator("[tabindex='-1'][aria-live]")).toBeFocused(); // focus lands on the new answer
  await page.locator("nav").first().getByRole("link", { name: /^Overview/ }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Needs attention (1)" })).toBeVisible();
  await expect(page.locator("[data-level] > p").first()).toHaveText("1 thing needs your attention.");
});

test("a finding on Overview opens its detail on Needs attention", async ({ page }) => {
  await open(page, "degraded", "/apps/job-hunter?range=1h");
  await settle(page);
  await page.getByRole("link", { name: "The slowest requests to /search now take about 9.8 s, usually 2.4 s" }).click();
  await expect(page).toHaveURL(/\/apps\/job-hunter\/attention\?range=1h#ins_degraded_slow$/);
  await expect(page.locator("article#ins_degraded_slow")).toBeFocused();
  await expect(page.locator("article#ins_degraded_slow")).toBeInViewport();
});

test("tabs work from the keyboard", async ({ page }) => {
  await open(page, "degraded", PATH);
  await settle(page);
  await page.getByRole("tab", { name: "Open (2)" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Resolved" })).toBeFocused();
  await expect(page.getByRole("tab", { name: "Resolved" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("Home");
  await expect(page.getByRole("tab", { name: "Open (2)" })).toHaveAttribute("aria-selected", "true");
});

test("server unreachable: says what to do", async ({ page }) => {
  await open(page, "error", PATH);
  await settle(page);
  await expect(page.getByRole("alert")).toContainText("Can't reach the llmops server at http://localhost:8765");
});

for (const scenario of ["healthy", "degraded", "cost-spike", "unusual-visitors"]) {
  for (const theme of THEMES) {
    for (const width of WIDTHS) {
      test(`attention accessible: ${scenario} ${theme} ${width}`, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await open(page, scenario, PATH);
        await settle(page);
        for (const summary of await page.locator("summary").all()) await summary.click(); // open every fold
        await expectAccessible(page);
        await expect(page.locator("html")).toHaveJSProperty("scrollWidth", width); // no sideways scroll
      });
    }
  }
}
