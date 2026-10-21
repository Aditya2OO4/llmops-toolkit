// Live request story (phase U4): a trace with known timings is posted to the real server, then the real UI
// must show its headline, the AI share within 1% of the seeded value, logs at their offsets, and raw spans.
// Runs after first-run.spec.ts (one worker, files in name order), which needs the empty database.
import { expect, test } from "@playwright/test";
import { LIVE_KEY } from "../playwright.live.config";

const TRACE = "5ac0ffee5ac0ffee5ac0ffee5ac0ffee";
const SEEDED_AI_SHARE = 2100 / 2400;

test("a seeded request tells its story", async ({ page, request }) => {
  const t0 = Date.now() / 1000 - 120;
  const base = { service: "live-story", env: "local", trace_id: TRACE };
  const span = (id: string, parent: string | null, kind: string, name: string, at: number, ms: number, attrs = {}) => ({
    ...base,
    type: "span",
    span_id: id,
    parent_id: parent,
    name,
    kind,
    start_ts: t0 + at,
    duration_ms: ms,
    status: "ok",
    attrs,
  });
  const log = (at: number, msg: string) => ({
    ...base,
    type: "log",
    ts: t0 + at,
    span_id: "00000000000000a1",
    level: "INFO",
    msg,
    logger: "app",
    fields: {},
  });
  const events = [
    span("00000000000000a1", null, "http_server", "POST /apply", 0, 2400, { "http.route": "/apply", "http.method": "POST", "http.status": 200 }),
    span("00000000000000a2", "00000000000000a1", "llm", "chat", 0.2, 2100),
    {
      ...base,
      type: "llm",
      ts: t0 + 2.3,
      span_id: "00000000000000a2",
      provider: "groq",
      model: "llama-3.3-70b",
      prompt_version: "v1",
      input_tokens: 812,
      output_tokens: 240,
      cost_usd: 0.0004,
      latency_ms: 2100,
      ttft_ms: null,
      streaming: false,
      error: null,
    },
    log(1.0, "asked the model"),
    log(2.3, "answer received"),
  ];
  const res = await request.post("/v1/ingest", { headers: { Authorization: `Bearer ${LIVE_KEY}` }, data: events });
  expect(res.status()).toBe(202);
  expect((await res.json()).accepted).toBe(events.length);

  await expect(async () => {
    const story = await request.get(`/api/v1/requests/${TRACE}`);
    expect(story.status()).toBe(200);
  }).toPass({ timeout: 10_000 }); // the server writes in batches

  await page.goto(`/requests/${TRACE}`);
  await expect(page.getByText("This request took 2.4 s.", { exact: true })).toBeVisible();
  const lead = page.getByText(/^About 2\.1 s of that \(([\d.]+)%\) was waiting for the AI model \(groq, llama-3\.3-70b\)\.$/);
  await expect(lead).toBeVisible();
  const share = Number((await lead.textContent())!.match(/\(([\d.]+)%\)/)![1]) / 100;
  expect(Math.abs(share - SEEDED_AI_SHARE)).toBeLessThanOrEqual(0.01 * SEEDED_AI_SHARE);
  console.log(`U4 evidence: AI share on screen ${(share * 100).toFixed(1)}%, seeded ${(SEEDED_AI_SHARE * 100).toFixed(1)}%`);

  const logAt = await page.locator('li[data-kind="log"]').evaluateAll((els) => els.map((el) => el.textContent));
  expect(logAt).toEqual(["1.0 sLogasked the model", "2.3 sLoganswer received"]);
  await page.getByText("Details", { exact: true }).click();
  await expect(page.getByText("Raw spans (2)")).toBeVisible();
  await expect(page.locator("pre")).toContainText(TRACE);
});
