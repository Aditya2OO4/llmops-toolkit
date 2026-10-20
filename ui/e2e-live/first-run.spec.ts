// U1 acceptance on the real server: empty database -> Setup; one event with the key -> Connected within 5 s.
import { randomBytes } from "node:crypto";
import { expect, test } from "@playwright/test";
import { LIVE_KEY } from "../playwright.live.config";
import { expectAccessible } from "../e2e/helpers";

const APP = "first-run-check";

test("a fresh install goes to setup, and one event flips it to connected", async ({ page, request }) => {
  await page.goto("/apps/anything");
  await expect(page).toHaveURL(/\/setup$/);
  await page.goto("/");
  await expect(page).toHaveURL(/\/setup$/);
  await expect(page.getByText("Waiting for your first request...")).toBeVisible();
  // the snippet carries this server's own address and key
  const code = page.getByLabel("Add these lines where your app starts", { exact: true });
  await expect(code).toContainText(`api_key="${LIVE_KEY}",`);
  await expect(code).toContainText(`url="${new URL(page.url()).origin}",`);
  await expectAccessible(page);

  const now = Date.now() / 1000;
  const event = {
    type: "span",
    service: APP,
    env: "local",
    trace_id: randomBytes(16).toString("hex"),
    span_id: randomBytes(8).toString("hex"),
    parent_id: null,
    name: "GET /hello",
    kind: "http_server",
    start_ts: now,
    duration_ms: 12.5,
    status: "ok",
    attrs: { "http.route": "/hello", "http.method": "GET", "http.status": 200 },
  };
  const posted = Date.now();
  const res = await request.post("/v1/ingest", {
    headers: { Authorization: `Bearer ${LIVE_KEY}` },
    data: [event],
  });
  expect(await res.json()).toMatchObject({ accepted: 1, rejected: 0 });

  await expect(page.getByText("Yes, your app is connected.")).toBeVisible({ timeout: 5_000 });
  console.log(`U1 evidence: Setup showed "Connected" ${Date.now() - posted} ms after the event was posted (limit 5000 ms)`);
  await expect(page.getByText(`We are receiving data from ${APP}.`)).toBeVisible();
  await expectAccessible(page);

  await page.getByRole("link", { name: "Open overview" }).click();
  await expect(page).toHaveURL(new RegExp(`/apps/${APP}$`));
  await expect(page.locator("#main-heading")).toHaveText("Is my app OK right now?");
});
