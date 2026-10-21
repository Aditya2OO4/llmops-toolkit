// U5 AI usage: spend with its comparison, the chart (total, marker, usual band, numbers table),
// both bar lists, most expensive requests opening their stories; axe in both themes at 3 widths.
import { expect, expectAccessible, open, settle, test, THEMES, WIDTHS } from "./helpers";

const PATH = "/apps/job-hunter/ai";

test("cost spike: answer, comparison, chart total and the bar lists", async ({ page }) => {
  await open(page, "cost-spike", PATH);
  await settle(page);
  await expect(page.getByText("You spent $3.38 on AI in the last 24 hours.")).toBeVisible();
  await expect(page.getByText("That is 2.4 times the usual $1.40.")).toBeVisible();
  await expect(page.locator("figcaption")).toContainText("AI spend per 30 minutes. $3.38 in total;");
  await expect(page.locator("figcaption")).toContainText("Shaded: the usual range at this time of day");
  await expect(page.getByText("v4 started")).toBeVisible(); // marker where the prompt version changed
  const models = page.getByRole("region", { name: "By model" }).getByRole("listitem");
  await expect(models).toHaveCount(2);
  await expect(models.first()).toContainText("llama-3.3-70b");
  await expect(models.first()).toContainText("typically about 1.9 s, 2 failed");
  const versions = page.getByRole("region", { name: "By prompt version" }).getByRole("listitem");
  await expect(versions.first()).toContainText("v3");
});

test("hovering a bar shows its time and amount; the numbers are also a table", async ({ page }) => {
  await open(page, "healthy", PATH);
  await settle(page);
  const plot = page.getByRole("img", { name: /^AI spend per 30 minutes/ });
  const box = (await plot.boundingBox())!;
  await page.mouse.move(box.x + box.width - 4, box.y + box.height - 10);
  await expect(page.getByText(/^\d{2}:\d{2} (AM|PM): \$\d/)).toBeVisible();
  await page.getByText("See the numbers").click();
  await expect(page.getByRole("columnheader", { name: "Usual" })).toBeVisible();
  await expect(page.locator("figure table tbody tr")).toHaveCount(48);
});

test("the range switch changes the chart steps", async ({ page }) => {
  await open(page, "healthy", `${PATH}?range=1h`);
  await settle(page);
  await expect(page.locator("figcaption")).toContainText("AI spend per minute.");
  await expect(page.getByText(/^You spent \$0\.0\d+ on AI in the last hour\.$/)).toBeVisible();
});

test("the most expensive request opens its story", async ({ page }) => {
  await open(page, "healthy", PATH);
  await settle(page);
  const region = page.getByRole("region", { name: "Most expensive requests" });
  await region.getByRole("link").first().click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("What happened in this request?");
  await expect(page.getByText(/was waiting for the AI model/)).toBeVisible();
});

for (const [name, scenario] of [["ai", "cost-spike"], ["ai-new", "healthy"]] as const) {
  for (const theme of THEMES) {
    for (const width of WIDTHS) {
      test(`${name} accessible: ${theme} ${width}`, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await open(page, scenario, name === "ai" ? PATH : "/apps/research-agent/ai");
        await settle(page);
        for (const summary of await page.locator("summary").all()) await summary.click();
        await expectAccessible(page);
        await expect(page.locator("html")).toHaveJSProperty("scrollWidth", width);
      });
    }
  }
}
