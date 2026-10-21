// U6 Quality: the newest two versions compared check by check (Worse with the size of the change),
// the cases that got worse with their question and answer, the pickers, the finding's link,
// the Overview vital's link, "Test run" vs "Live sample"; axe in both themes at 3 widths.
import { expect, expectAccessible, open, settle, test, THEMES, WIDTHS } from "./helpers";

const PATH = "/apps/job-hunter/quality";

test("quality regression: Worse, by how much, and the cases that got worse", async ({ page }) => {
  await open(page, "quality-regression", PATH);
  await settle(page);
  await expect(page.getByText("Prompt version v4 made answers worse than v3.")).toBeVisible();
  await expect(page.getByText('"Sticks to the sources" went from 87 to 75.3 (down 11.7).', { exact: false })).toBeVisible();
  const row = page.getByRole("row", { name: /Sticks to the sources/ });
  await expect(row.getByRole("cell").nth(2)).toHaveText("−11.7");
  await expect(row).toContainText("Worse");
  await expect(page.getByRole("row", { name: /Answers the question/ })).toContainText("Same");
  await expect(page.getByRole("heading", { name: "Cases that got worse (7)" })).toBeVisible();
  const first = page.locator("details").filter({ hasText: "q29: Sticks to the sources, 95 to 20" });
  await first.locator("summary").click();
  await expect(first.getByText("Which of my skills match the Data Engineer role at Acme?")).toBeVisible();
});

test("the pickers change what is compared and keep it in the address", async ({ page }) => {
  await open(page, "healthy", PATH);
  await settle(page);
  await expect(page.getByLabel("Before")).toHaveValue("v3");
  await expect(page.getByLabel("After")).toHaveValue("v4");
  await page.getByLabel("Before").selectOption("v2");
  await expect(page).toHaveURL(/a=v2/);
  await expect(page).toHaveURL(/b=v4/);
  await expect(page.getByText("Prompt version v4 made answers better than v2.")).toBeVisible();
});

test("the QUAL-001 finding opens this comparison", async ({ page }) => {
  await open(page, "quality-regression", "/apps/job-hunter/attention");
  await settle(page);
  await page.getByRole("link", { name: "Compare v3 and v4" }).first().click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Did my last change make answers better or worse?");
  await expect(page.getByText("Prompt version v4 made answers worse than v3.")).toBeVisible();
});

test("the Overview quality vital opens Quality", async ({ page }) => {
  await open(page, "healthy", "/apps/job-hunter");
  await settle(page);
  await page.locator('[data-vital="Answer quality"]').getByRole("link", { name: "Compare versions" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Did my last change make answers better or worse?");
});

test("live samples are labelled and never matched case by case", async ({ page }) => {
  await open(page, "cost-spike", PATH);
  await settle(page);
  await expect(page.getByText("Before: v3, test run with 40 cases. After: v4, live sample with 40 cases.")).toBeVisible();
  await expect(page.getByText(/single cases cannot be matched/)).toBeVisible();
});

test("an app without quality checks gets an invitation, not an empty table", async ({ page }) => {
  await open(page, "healthy", "/apps/research-agent/quality");
  await settle(page);
  await expect(page.getByText("No quality checks yet.")).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
});

for (const [name, scenario, path] of [
  ["quality", "quality-regression", PATH],
  ["quality-live", "cost-spike", PATH],
  ["quality-none", "healthy", "/apps/research-agent/quality"],
] as const) {
  for (const theme of THEMES) {
    for (const width of [320, ...WIDTHS]) {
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
