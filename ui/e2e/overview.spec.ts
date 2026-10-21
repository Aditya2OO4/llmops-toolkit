// U2 Overview: per scenario, the verdict, the four vital values with comparisons, and the Pulse text summary.
import { expect, open, settle, test } from "./helpers";

interface Expected {
  verdict: string;
  pulse: string;
  vitals: [string, string, string, string]; // Reliability, Speed, AI spend, Answer quality
  compare: [string, string, string, string];
  attention: number | null; // null: the list is hidden, because "nothing needs you" would contradict the verdict
}

const EXPECTED: Record<string, Expected> = {
  healthy: {
    verdict: "Everything looks healthy.",
    pulse: "Last hour: 60 normal minutes, 0 failing, 0 silent.",
    vitals: ["99.2%", "about 0.8 s", "$1.42", "87 / 100"],
    compare: ["Up 0.3% from yesterday", "Usual: 2.9 s.", "Usual: $1.10 per day.", "Up 1 from the previous version"],
    attention: 0,
  },
  degraded: {
    verdict: "job-hunter is having a problem right now.",
    pulse: "Last hour: 40 normal minutes, 6 slow, 14 failing, 0 silent.",
    vitals: ["95.1%", "about 1.1 s", "$1.42", "87 / 100"],
    compare: ["Down 4.2% from yesterday", "Slowest 1 in 20 takes 6.2 s.", "About $0.0041 per request.", "Up 1 from the previous version"],
    attention: 2,
  },
  "cost-spike": {
    verdict: "1 thing needs your attention.",
    pulse: "Last hour: 60 normal minutes, 0 failing, 0 silent.",
    vitals: ["99.2%", "about 0.8 s", "$3.38", "87 / 100"],
    compare: ["Up 0.3% from yesterday", "Usual: 2.9 s.", "Usual: $1.40 per day.", "Up 1 from the previous version"],
    attention: 1,
  },
  "quality-regression": {
    verdict: "1 thing needs your attention.",
    pulse: "Last hour: 60 normal minutes, 0 failing, 0 silent.",
    vitals: ["99.2%", "about 0.8 s", "$1.42", "76 / 100"],
    compare: ["Up 0.3% from yesterday", "Usual: 2.9 s.", "Usual: $1.10 per day.", "Down 13 from the previous version"],
    attention: 1,
  },
  silent: {
    verdict: "job-hunter went quiet 47 minutes ago.",
    pulse: "Last hour: 13 normal minutes, 0 failing, 47 silent.",
    vitals: ["99.4%", "about 0.8 s", "$1.42", "87 / 100"],
    compare: ["Up 0.2% from yesterday", "Usual: 2.9 s.", "Usual: $1.10 per day.", "Up 1 from the previous version"],
    attention: 1, // SILENT-001
  },
};

const VITALS = ["Reliability", "Speed", "AI spend", "Answer quality"] as const;

for (const [scenario, want] of Object.entries(EXPECTED)) {
  test(`overview numbers: ${scenario}`, async ({ page }) => {
    await open(page, scenario);
    await settle(page);
    await expect(page.locator("[data-level] > p").first()).toHaveText(want.verdict);
    await expect(page.getByRole("img", { name: /Requests per minute, last hour/ })).toHaveAccessibleName(
      `Requests per minute, last hour. ${want.pulse}`,
    );
    await expect(page.locator("figcaption")).toContainText(want.pulse);
    for (const [i, name] of VITALS.entries()) {
      const vital = page.locator(`[data-vital="${name}"]`);
      await expect(vital.locator("p").first()).toHaveText(want.vitals[i] as string);
      await expect(vital).toContainText(want.compare[i] as string);
    }
    const heading = page.getByRole("heading", { level: 2, name: /^Needs attention/ });
    if (want.attention === null) {
      await expect(heading).toHaveCount(0);
      await expect(page.getByText("Nothing needs your attention.")).toHaveCount(0);
      return;
    }
    await expect(heading).toHaveText(want.attention ? `Needs attention (${want.attention})` : "Needs attention");
    if (!want.attention) await expect(page.getByText("Nothing needs your attention.")).toBeVisible();
  });
}

test("a problem links straight to its evidence, keeping the range", async ({ page }) => {
  await open(page, "degraded", "/apps/job-hunter?range=1h");
  await settle(page);
  await page.getByRole("link", { name: "See failed requests" }).click();
  await expect(page).toHaveURL(/\/apps\/job-hunter\/requests\?range=1h&tab=failed&route=%2Fapply$/);
});

test("a new app says it needs more traffic and that quality is not measured, never a fake number", async ({ page }) => {
  await open(page, "healthy", "/apps/research-agent");
  await settle(page);
  await expect(page.locator('[data-vital="Reliability"]')).toContainText("Needs more traffic to compare with usual.");
  await expect(page.locator('[data-vital="Speed"]')).toContainText("Needs more traffic to compare with usual.");
  const quality = page.locator('[data-vital="Answer quality"]');
  await expect(quality.locator("p").first()).toHaveText("Not measured yet");
  await expect(quality.getByRole("link", { name: "Set up a quality check" })).toHaveAttribute("href", /quickstart\.md#offline-evals/);
  await expect(page.getByText("No changes in the last 24 hours.")).toBeVisible();
});

test("range switching asks for the new range and keeps the answer on screen", async ({ page }) => {
  await open(page, "healthy");
  await settle(page);
  await page.getByRole("button", { name: "Last 7 days" }).click();
  await expect(page).toHaveURL(/range=7d/);
  await expect(page.locator('[data-vital="AI spend"]')).toContainText("spent on AI in the last 7 days");
  await expect(page.locator('[data-vital="AI spend"]')).toContainText("per week");
  await expect(page.locator("[data-level] > p").nth(1)).toContainText("in the last 7 days");
});
