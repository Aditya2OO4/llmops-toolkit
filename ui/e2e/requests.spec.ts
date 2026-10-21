// U4 Requests and request story: the known story's headline and AI share (seeded 87.5%), logs at
// their offsets, Details with raw spans, the keyboard-only path from Needs attention, axe.
import { expect, expectAccessible, open, settle, test, THEMES, WIDTHS } from "./helpers";

const KNOWN = "/requests/4bf92f3577b34da6a3ce929d0e0e4736";
const SEEDED_AI_SHARE = 0.875; // 2.1 s of 2.4 s (ui/src/mocks/scenarios/requests.ts)

test("the known request story: headline and AI share within 1% of the seeded value", async ({ page }) => {
  await open(page, "healthy", KNOWN);
  await settle(page);
  await expect(page.getByText("This request took 2.4 s.", { exact: true })).toBeVisible();
  const lead = page.getByText(/^About 2\.1 s of that \(([\d.]+)%\) was waiting for the AI model \(groq, llama-3\.3-70b\)\.$/);
  await expect(lead).toBeVisible();
  const share = Number((await lead.textContent())!.match(/\(([\d.]+)%\)/)![1]) / 100;
  expect(Math.abs(share - SEEDED_AI_SHARE)).toBeLessThanOrEqual(0.01 * SEEDED_AI_SHARE);
});

test("logs sit between the steps at the moment they happened, and Details has the raw spans", async ({ page }) => {
  await open(page, "healthy", KNOWN);
  await settle(page);
  const lines = page.locator("ol > li");
  const text = await lines.evaluateAll((els) => els.map((el) => `${el.getAttribute("data-kind")} ${el.firstElementChild?.textContent}`));
  expect(text).toEqual(["http_server 0.0 s", "log 0.1 s", "db 0.1 s", "llm 0.2 s", "log 1.1 s", "task 2.3 s", "log 2.4 s", "end 2.4 s"]);
  await expect(page.locator('li[data-kind="log"]').nth(1)).toContainText("asked the model to score the resume");
  await expect(page.getByText("Raw spans (4)")).toBeHidden();
  await page.getByText("Details", { exact: true }).click();
  await expect(page.getByText("Raw spans (4)")).toBeVisible();
  await expect(page.locator("pre")).toContainText('"kind": "llm"');
});

test("keyboard only: from a Needs attention item to its request story", async ({ page }) => {
  await open(page, "degraded", "/apps/job-hunter/attention");
  await settle(page);
  const evidence = page.getByRole("link", { name: "See failed requests" }).first();
  for (let i = 0; i < 40 && !(await evidence.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press("Tab");
  await expect(evidence).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/apps\/job-hunter\/requests\?tab=failed&route=%2Fapply$/);
  await expect(page.getByText("6 requests to /apply failed in the last 24 hours.")).toBeVisible();
  const firstRow = page.locator("tbody a").first();
  for (let i = 0; i < 40 && !(await firstRow.evaluate((el) => el === document.activeElement)); i += 1) await page.keyboard.press("Tab");
  await expect(firstRow).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("What happened in this request?");
  await expect(page.getByText(/^This request failed after 0\.\d s with error 500\.$/)).toBeVisible();
  await expect(page.locator('li[data-kind="log"]')).toContainText("could not reach the resume parser");
});

test("Requests tabs and rows", async ({ page }) => {
  await open(page, "degraded", "/apps/job-hunter/requests?tab=slowest");
  await settle(page);
  await expect(page.locator("tbody tr")).toHaveCount(20);
  await expect(page.locator("tbody tr").first()).toContainText("GET /search");
  await page.getByRole("tab", { name: "Recent" }).click();
  await expect(page).toHaveURL(/tab=recent/);
  await expect(page.getByText("20 requests in the last 24 hours.")).toBeVisible();
});

for (const [name, path, scenario] of [
  ["requests", "/apps/job-hunter/requests", "degraded"],
  ["requests-empty", "/apps/job-hunter/requests", "healthy"],
  ["story", KNOWN, "healthy"],
] as const) {
  for (const theme of THEMES) {
    for (const width of WIDTHS) {
      test(`${name} accessible: ${theme} ${width}`, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await open(page, scenario, path);
        await settle(page);
        for (const summary of await page.locator("summary").all()) await summary.click();
        await expectAccessible(page);
        await expect(page.locator("html")).toHaveJSProperty("scrollWidth", width);
      });
    }
  }
}
