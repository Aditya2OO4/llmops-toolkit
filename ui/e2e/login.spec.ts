// Sign-in (0.2.0): the Login screen is accessible in both themes, fits a phone, and says plainly
// when the password is wrong. The demo has no password; "wrong" makes the mock answer 401.
import { en } from "../src/copy/en";
import { expect, expectAccessible, open, test, THEMES } from "./helpers";

for (const theme of THEMES) {
  test(`login screen is accessible (${theme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await open(page, "healthy", "/login");
    await expect(page.getByRole("heading", { name: en.login.question })).toBeVisible();
    await expectAccessible(page);
  });
}

test("wrong password: a plain message, and the field is marked", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await open(page, "healthy", "/login");
  await page.getByLabel(en.login.password, { exact: true }).fill("wrong");
  await page.getByRole("button", { name: en.login.submit }).click();
  await expect(page.getByRole("alert")).toHaveText(en.login.wrong);
  await expect(page.getByLabel(en.login.password, { exact: true })).toHaveAttribute("aria-invalid", "true");
  await expect(page.locator("html")).toHaveJSProperty("scrollWidth", 320);
  await expectAccessible(page);
});

test("the demo has no password, so there is no Sign out", async ({ page }) => {
  await open(page, "healthy", "/apps/job-hunter");
  await expect(page.getByRole("button", { name: en.shell.signOut })).toHaveCount(0);
});
