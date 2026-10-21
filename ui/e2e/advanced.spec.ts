// U7 Advanced page (core stack vs advanced stack) and the g-then-letter keyboard shortcuts.
import { expect, open, settle, test } from "./helpers";

test("core stack: optional tools not running, no Grafana link, how to start them", async ({ page }) => {
  await open(page, "cost-spike", "/advanced");
  await settle(page);
  await expect(page.getByText(/Grafana, Prometheus and Loki are not running\. They are optional/)).toBeVisible();
  await expect(page.locator('[data-part="database"]')).toContainText("Working");
  await expect(page.locator('[data-part="grafana"]')).toContainText("Not running");
  await expect(page.getByText("Start them with: llmops up --advanced")).toBeVisible();
  await expect(page.getByRole("link", { name: /Grafana dashboards/ })).toHaveCount(0);
  await expect(page.getByRole("link", { name: /API docs/ })).toHaveAttribute("href", "http://localhost:8765/docs");
});

test("advanced stack: everything working and Grafana offered", async ({ page }) => {
  await open(page, "healthy", "/advanced");
  await settle(page);
  await expect(page.getByText("Everything llmops needs is working.")).toBeVisible();
  await expect(page.getByRole("link", { name: /Grafana dashboards/ })).toHaveAttribute("target", "_blank");
});

test("g then a letter moves between screens; not while typing", async ({ page }) => {
  await open(page, "healthy", "/apps/job-hunter");
  await settle(page);
  await page.keyboard.press("g");
  await page.keyboard.press("a");
  await expect(page.locator("#main-heading")).toHaveText("What should I fix first?");
  await page.keyboard.press("g");
  await page.keyboard.press("i");
  await expect(page.locator("#main-heading")).toHaveText("Where do my time and money go?");
  await expect(page).toHaveURL(/\/apps\/job-hunter\/ai$/);
  await page.getByLabel("App").focus();
  await page.keyboard.press("g");
  await page.keyboard.press("r");
  await expect(page.locator("#main-heading")).toHaveText("Where do my time and money go?");
});

test("Quality has no time range switch (it compares versions, not time)", async ({ page }) => {
  await open(page, "healthy", "/apps/job-hunter/quality");
  await settle(page);
  await expect(page.getByRole("button", { name: "Last 24 hours" })).toHaveCount(0);
  await open(page, "healthy", "/apps/job-hunter/ai");
  await expect(page.getByRole("button", { name: "Last 24 hours" })).toBeVisible();
});
