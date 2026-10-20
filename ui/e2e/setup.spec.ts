// Setup (docs/PRODUCT_UX.md Section 6): waiting, troubleshooting after 60 s, connected, server unreachable.
import { expect, expectAccessible, open, settle, test, THEMES, WIDTHS } from "./helpers";

const STATES = [
  { name: "waiting", scenario: "empty", late: false, answer: "Not yet. Follow the three steps below." },
  { name: "late", scenario: "empty", late: true, answer: "Not yet. Nothing has arrived in the last minute." },
  { name: "connected", scenario: "healthy", late: false, answer: "Yes, your apps are connected." },
] as const;

test("a fresh install lands on setup and waits for the first request", async ({ page }) => {
  await open(page, "empty", "/apps/my-app");
  await settle(page);
  await expect(page).toHaveURL(/\/setup/);
  await expect(page.getByText("Not yet. Follow the three steps below.")).toBeVisible();
  await expect(page.getByText("Waiting for your first request...")).toBeVisible();
  await expect(page.getByLabel("Install the toolkit", { exact: true })).toHaveText("pip install llmops-toolkit");
  const code = page.getByLabel("Add these lines where your app starts", { exact: true });
  await expect(code).toContainText('url="http://localhost:8765",');
  await expect(code).toContainText('api_key="dev-demo-key-not-real-me",');
  await expect(code).toContainText("lo.instrument_fastapi(app)");
  await expect(page.getByText("Things to check")).toHaveCount(0);
});

test("after a minute with nothing, setup shows what to check (simulated clock)", async ({ page }) => {
  await page.clock.install();
  await open(page, "empty", "/setup");
  await settle(page);
  await page.clock.fastForward(59_000);
  await expect(page.getByText("Things to check")).toHaveCount(0);
  await page.clock.fastForward(2_000);
  await expect(page.getByText("Not yet. Nothing has arrived in the last minute.")).toBeVisible();
  await expect(page.getByText("Things to check")).toBeVisible();
  await expect(page.getByText("http://localhost:8765/healthz")).toBeVisible();
  await expect(page.getByLabel("Things to check", { exact: true })).toHaveText("llmops doctor");
});

test("connected setup offers the overview", async ({ page }) => {
  await open(page, "healthy", "/setup");
  await settle(page);
  await expect(page.getByText("We are receiving data from job-hunter and research-agent.")).toBeVisible();
  await page.getByRole("link", { name: "Open overview" }).click();
  await expect(page).toHaveURL(/\/apps\/job-hunter$/);
  await expect(page.locator("#main-heading")).toHaveText("Is my app OK right now?");
});

test("kind-of-app tabs and copy work from the keyboard", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await open(page, "empty", "/setup");
  await settle(page);
  await page.getByRole("tab", { name: "FastAPI" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Celery" })).toBeFocused();
  await expect(page.getByRole("tabpanel")).toContainText("lo.instrument_celery(celery_app)");
  await page.keyboard.press("End");
  await expect(page.getByRole("tabpanel")).toContainText('with lo.span("my-step"):');
  await page.keyboard.press("Tab"); // the code block (scrollable, so focusable)
  await page.keyboard.press("Tab");
  const copy = page.getByRole("button", { name: "Copy: Add these lines where your app starts" });
  await expect(copy).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(copy).toContainText("Copied");
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied.replace(/\r\n/g, "\n")).toContain('lo.init(\n    service="my-app",'); // Windows clipboard uses CRLF
});

test("setup says what to do when the server cannot be reached", async ({ page }) => {
  await open(page, "error", "/setup");
  await settle(page);
  await expect(page.getByRole("alert")).toContainText("Can't reach the llmops server");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

for (const state of STATES) {
  for (const theme of THEMES) {
    for (const width of WIDTHS) {
      test(`setup accessible: ${state.name} ${theme} ${width}`, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        if (state.late) await page.clock.install();
        await open(page, state.scenario, "/setup");
        await settle(page);
        if (state.late) await page.clock.fastForward(61_000);
        await expect(page.getByText(state.answer, { exact: true })).toBeVisible();
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
        expect(overflow, "no sideways scroll").toBe(false);
        await expectAccessible(page);
      });
    }
  }
}
