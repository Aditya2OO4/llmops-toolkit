// App map (A6) on the real server: post one request with a parent, a child and an AI call; the map shows
// three steps, the arrows from the endpoint and the seeded cost; the request story links to the step and back.
import { randomBytes } from "node:crypto";
import { expect, test } from "@playwright/test";
import { LIVE_KEY } from "../playwright.live.config";
import { expectAccessible } from "../e2e/helpers";

const APP = "map-live";
const COST = 0.0123;

test("one request gives three steps, the arrows and the cost; the story links to the step and back", async ({ page, request }) => {
  const now = Date.now() / 1000;
  const trace = randomBytes(16).toString("hex");
  const [root, db, ai] = [randomBytes(8).toString("hex"), randomBytes(8).toString("hex"), randomBytes(8).toString("hex")];
  const base = { service: APP, env: "local", trace_id: trace };
  const events = [
    {
      ...base, type: "span", span_id: root, parent_id: null, name: "GET /live-map", kind: "http_server",
      start_ts: now - 2, duration_ms: 400, status: "ok",
      attrs: { "http.route": "/live-map", "http.method": "GET", "http.status": 200, "code.function": "live.api.live_map", "code.file": "live/api.py", "code.line": 12 },
    },
    { ...base, type: "span", span_id: db, parent_id: root, name: "SELECT", kind: "db", start_ts: now - 1.9, duration_ms: 30, status: "ok", attrs: {} },
    {
      ...base, type: "span", span_id: ai, parent_id: root, name: "llm test/model", kind: "llm", start_ts: now - 1.8, duration_ms: 250, status: "ok",
      attrs: { "code.function": "live.pipeline.ask_model", "code.file": "live/pipeline.py", "code.line": 31, "llm.model": "model", "llm.provider": "test" },
    },
    {
      ...base, type: "llm", ts: now - 1.6, span_id: ai, provider: "test", model: "model", input_tokens: 100, output_tokens: 40,
      cost_usd: COST, latency_ms: 250, streaming: false,
    },
  ];
  const res = await request.post("/v1/ingest", { headers: { Authorization: `Bearer ${LIVE_KEY}` }, data: events });
  expect(await res.json()).toMatchObject({ accepted: 4, rejected: 0 });

  // the server writes in the background: wait until the map has the three steps
  await expect
    .poll(async () => ((await (await request.get(`/api/v1/apps/${APP}/map`)).json()) as { steps: unknown[] }).steps.length, { timeout: 15_000 })
    .toBe(3);
  const api = (await (await request.get(`/api/v1/apps/${APP}/map`)).json()) as {
    state: string; edges: { calls: number }[]; steps: { title: string; cost_usd: number; cost_below_usd: number; code: { file: string } | null }[];
  };
  expect(api.state).toBe("learning"); // one request is far below the 20 needed for claims
  expect(api.edges).toHaveLength(2); // the endpoint started the lookup and the AI call
  const byTitle = Object.fromEntries(api.steps.map((s) => [s.title, s]));
  expect(byTitle["ask_model"]?.cost_usd).toBeCloseTo(COST, 6);
  expect(byTitle["GET /live-map"]?.cost_below_usd).toBeCloseTo(COST, 6);
  expect(byTitle["GET /live-map"]?.code?.file).toBe("live/api.py");

  await page.goto(`/apps/${APP}/map`);
  await expect(page.getByText(`${APP} has 3 steps.`)).toBeVisible();
  await expect(page.getByRole("region", { name: "Picture of how your app works" }).locator("button")).toHaveCount(3);
  await page.getByRole("button", { name: "List" }).click();
  const row = page.locator("ol > li").filter({ hasText: "ask_model" });
  await expect(row).toContainText("cost $0.01");
  await expectAccessible(page);

  // the endpoint's details name both steps it started, and lead to the request
  await page.getByRole("button", { name: "GET /live-map", exact: true }).click();
  const panel = page.getByRole("region", { name: "GET /live-map" });
  await expect(panel).toContainText("live.api.live_map in live/api.py, line 12");
  await expect(panel).toContainText("It calls");
  await expect(panel).toContainText("ask_model");
  await expect(panel).toContainText("SELECT");

  // from the request story to the step on the map and back, by keyboard
  await page.goto(`/requests/${trace}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("What happened in this request?");
  const links = page.getByRole("link", { name: /^See this step on the app map: / });
  await expect(links).toHaveCount(3);
  await links.last().focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/apps/${APP}/map[?]step=st_`));
  await expect(page.getByRole("heading", { name: "Where it lives in your code" })).toBeVisible();
  await expectAccessible(page);
});
