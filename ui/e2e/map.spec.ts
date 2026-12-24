// App map (A4): the answer, the steps, the details panel, every state, the keyboard path, and axe.
import { expect, expectAccessible, open, settle, test, THEMES, WIDTHS } from "./helpers";

const PATH = "/apps/job-hunter/map";
const rows = (page: import("@playwright/test").Page) => page.locator('button[id^="step-"]');

test("healthy: the answer, seven steps, the biggest first (list)", async ({ page }) => {
  await open(page, "healthy", `${PATH}?view=list`);
  await settle(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("How does my app work, and where do time and money go?");
  await expect(page.getByText("job-hunter has 7 steps.")).toBeVisible();
  await expect(page.getByText("Most of the time goes to score_resume, which asks the AI model.")).toBeVisible();
  await expect(rows(page)).toHaveCount(7);
  await expect(rows(page).first()).toContainText("score_resume");
  await expect(page.locator("ol > li").first()).toContainText("62% of the time");
  await expect(page.getByText(/Based on what ran in the last 24 hours/)).toBeVisible();
});

test("degraded: the failing step is named and flagged", async ({ page }) => {
  await open(page, "degraded", `${PATH}?view=list`);
  await settle(page);
  await expect(page.getByText("POST /apply is failing: 12 of every 100 calls failed.")).toBeVisible();
  await expect(page.locator("ol > li").filter({ hasText: "POST /apply" })).toContainText("67 failed");
});

test("wide screens get the picture: a box per step, lines behind them, the list one click away", async ({ page }) => {
  await open(page, "healthy", PATH);
  await settle(page);
  await expect(page.getByRole("region", { name: "Picture of how your app works" })).toBeVisible();
  await expect(rows(page)).toHaveCount(7);
  await expect(page.getByRole("region", { name: "Picture of how your app works" }).locator("svg[focusable='false'] > path")).toHaveCount(5); // one line per arrow
  await page.getByRole("button", { name: "List" }).click();
  await expect(page).toHaveURL(/view=list/);
  await expect(page.getByRole("region", { name: "Picture of how your app works" })).toHaveCount(0);
  await expect(page.locator("ol > li")).toHaveCount(7);
});

test("the arrow keys follow the arrows and Escape returns to the box", async ({ page }) => {
  await open(page, "healthy", PATH);
  await settle(page);
  const apply = page.getByRole("button", { name: "POST /apply", exact: true });
  await apply.focus();
  await page.keyboard.press("ArrowRight"); // the first step it starts
  await expect(page.getByRole("button", { name: "score_resume", exact: true })).toBeFocused();
  await page.keyboard.press("ArrowLeft"); // what started it
  await expect(apply).toBeFocused();
  await page.keyboard.press("ArrowDown"); // the next starting point in the same column
  await expect(page.getByRole("button", { name: "GET /jobs", exact: true })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "GET /jobs" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "GET /jobs", exact: true })).toBeFocused();
});

test("show: cost changes the emphasis and the line under each step", async ({ page }) => {
  await open(page, "healthy", PATH);
  await settle(page);
  await page.getByRole("button", { name: "Cost" }).click();
  await expect(page).toHaveURL(/show=cost/);
  await expect(page.getByRole("button", { name: "score_resume", exact: true }).locator("xpath=../span[1]")).toContainText("cost $");
});

test("a phone gets the list and no View switch", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await open(page, "healthy", PATH);
  await settle(page);
  await expect(page.getByRole("region", { name: "Picture of how your app works" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Picture" })).toHaveCount(0);
  await expect(page.locator("ol > li")).toHaveCount(7);
});

test("a step opens with where it lives, who calls it and its links", async ({ page }) => {
  await open(page, "degraded", PATH);
  await settle(page);
  await page.getByRole("button", { name: "POST /apply", exact: true }).click();
  const panel = page.getByRole("region", { name: "POST /apply" });
  await expect(panel).toContainText("job_hunter.api.apply in job_hunter/api.py, line 42");
  await expect(panel).toContainText("It calls");
  await panel.getByRole("link", { name: "See failed requests" }).click();
  await expect(page).toHaveURL(/\/apps\/job-hunter\/requests\?tab=failed&route=%2Fapply/);
});

test("the keyboard reaches a step from the navigation and Escape returns to it", async ({ page }) => {
  await open(page, "healthy", "/apps/job-hunter");
  await settle(page);
  await page.keyboard.press("g");
  await page.keyboard.press("m");
  await expect(page).toHaveURL(/\/apps\/job-hunter\/map/);
  await expect(page.locator("#main-heading")).toBeFocused();
  const first = rows(page).first();
  await first.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "POST /apply" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("region", { name: "POST /apply" })).toHaveCount(0);
  await expect(first).toBeFocused();
});

test("the navigation has an App map link", async ({ page }) => {
  await open(page, "healthy", "/apps/job-hunter");
  await page.getByRole("navigation").getByRole("link", { name: "App map" }).first().click();
  await expect(page).toHaveURL(/\/apps\/job-hunter\/map/);
  await expect(rows(page)).toHaveCount(7);
});

test("the demo shapes: learning, endpoints only, old toolkit, big", async ({ page }) => {
  await open(page, "healthy", `${PATH}?map=learning`);
  await expect(page.getByText(/Still learning how your app works/)).toBeVisible();
  await open(page, "healthy", `${PATH}?map=endpoints-only`);
  await expect(page.getByText(/Only your endpoints show so far/)).toBeVisible();
  await open(page, "healthy", `${PATH}?map=old-sdk`);
  await expect(page.getByText(/Update the llmops toolkit in your app/)).toBeVisible();
  await open(page, "healthy", `${PATH}?map=big`);
  await expect(page.getByText(/20 more steps are not shown/)).toBeVisible();
  await expect(rows(page)).toHaveCount(60); // more than 40 steps: the list is the default
  await open(page, "healthy", `${PATH}?map=big&view=picture`);
  await expect(page.getByText("The picture shows the 25 most important of 60 steps.")).toBeVisible();
  await expect(rows(page)).toHaveCount(25);
  await page.getByRole("button", { name: "Show all steps as a list" }).click();
  await expect(rows(page)).toHaveCount(60);
});

test("a fresh install goes to Setup and an unreachable server says so", async ({ page }) => {
  await open(page, "empty", PATH);
  await expect(page).toHaveURL(/\/setup/);
  await open(page, "error", PATH);
  await expect(page.getByRole("alert")).toBeVisible();
});

for (const [name, scenario, query] of [
  ["healthy", "healthy", ""],
  ["degraded", "degraded", ""],
  ["big", "healthy", "?map=big"],
  ["learning", "healthy", "?map=learning"],
  ["list", "healthy", "?view=list"],
  ["cost", "healthy", "?show=cost"],
] as const) {
  for (const theme of THEMES) {
    for (const width of WIDTHS) {
      test(`map ${name} accessible: ${theme} ${width}`, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await open(page, scenario, `${PATH}${query}`);
        await settle(page);
        await rows(page).first().click(); // axe also sees an open details panel
        await expectAccessible(page);
        await expect(page.locator("html")).toHaveJSProperty("scrollWidth", width);
      });
    }
  }
}

test("from a failing step to that request's story, to the step on the map, and back, by keyboard", async ({ page }) => {
  await open(page, "degraded", `${PATH}?view=list`);
  await settle(page);
  await page.getByRole("button", { name: "POST /apply", exact: true }).focus();
  await page.keyboard.press("Enter");
  const panel = page.getByRole("region", { name: "POST /apply" });
  await panel.getByRole("link", { name: "Open that request" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("What happened in this request?");
  const toMap = page.getByRole("link", { name: /^See this step on the app map: / }).first();
  await toMap.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/apps\/job-hunter\/map\?.*step=st_/);
  await expect(page.getByRole("region", { name: "POST /apply" })).toBeVisible();
});

// All code (docs/APP_MAP.md Part 2): every part found in the code, what never ran, and the setup hint when it is off.
const parts = (page: import("@playwright/test").Page) => page.locator('button[id^="part-"]');

test("all code: the switch, the answer, never seen running, find, and a part's details", async ({ page }) => {
  await open(page, "healthy", PATH);
  await settle(page);
  await page.getByRole("button", { name: "All code" }).click();
  await expect(page).toHaveURL(/see=code/);
  await expect(page.getByText("Your code has 16 parts the map can name.")).toBeVisible();
  await expect(page.getByText("3 of them were never seen running in the last 24 hours.")).toBeVisible();
  await expect(page.getByText(/3 calls could not be followed/)).toBeVisible();
  await expect(page.getByRole("region", { name: "Picture of your code" })).toBeVisible();
  await expect(parts(page)).toHaveCount(16);
  await page.getByRole("button", { name: "List" }).click();
  await expect(page.locator("li").filter({ hasText: "DELETE /jobs/{job_id}" })).toContainText("Never seen running");
  await page.getByLabel("Find").fill("cover");
  await expect(parts(page)).toHaveCount(2);
  await page.getByRole("button", { name: "anthropic call in cover_letter" }).click();
  const panel = page.getByRole("region", { name: "anthropic call in cover_letter" });
  await expect(panel).toContainText("job_hunter/letters.py, line 15");
  await expect(panel).toContainText("@lo.track_llm");
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(page.getByRole("button", { name: "anthropic call in cover_letter" })).toBeFocused();
  await page.getByRole("button", { name: "What ran" }).click();
  await expect(rows(page)).toHaveCount(7);
});

test("all code is off until the server knows where the code is", async ({ page }) => {
  await open(page, "healthy", "/apps/research-agent/map?see=code");
  await expect(page.getByText("LLMOPS_CODE_MAP_ROOT=/path/to/your/app")).toBeVisible();
  await expect(page.getByText(/never run, changed or uploaded/)).toBeVisible();
});

for (const [name, path] of [
  ["picture", `${PATH}?see=code`],
  ["list", `${PATH}?see=code&view=list`],
  ["off", "/apps/research-agent/map?see=code"],
] as const) {
  for (const theme of THEMES) {
    for (const width of WIDTHS) {
      test(`all code ${name} accessible: ${theme} ${width}`, async ({ page }) => {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
        await open(page, "healthy", path);
        await settle(page);
        if (name !== "off") await parts(page).first().click(); // axe also sees an open details panel
        await expectAccessible(page);
        await expect(page.locator("html")).toHaveJSProperty("scrollWidth", width);
      });
    }
  }
}
