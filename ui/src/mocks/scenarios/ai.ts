// AI usage and cost-over-time fixtures. Derived from the scenario's own Overview spend and request
// stories, so the demo agrees with itself: groups add up to the spend, the chart adds up to it too,
// and "most expensive requests" open real stories.
import type { AiUsage, Range, Series, Summary } from "../../api/models";
import { seeded } from "./lib";
import type { Traffic } from "./requests";

type Spend = Summary["vitals"]["ai_spend"];

export interface AiSpec {
  // [provider, model, share of calls, share of cost, typical ms, failed]
  models: [string, string, number, number, number, number][];
  // [prompt version, share of calls, share of cost, typical ms, failed]
  versions: [string, number, number, number, number][];
  spikeLastHourUsd?: number; // cost-spike: most of the money went out in the last hour
}

export interface AiFixture {
  ai: AiUsage;
  series: Record<Range, Series>;
}

const STEP: Record<Range, number> = { "1h": 60, "6h": 600, "24h": 1800, "7d": 21_600 };
const LENGTH: Record<Range, number> = { "1h": 3600, "6h": 6 * 3600, "24h": 86_400, "7d": 7 * 86_400 };
const round6 = (v: number) => Math.round(v * 1e6) / 1e6;

function costSeries(now: number, range: Range, spend: Spend, seed: number, spec: AiSpec, markers: Series["markers"]): Series {
  const step = STEP[range];
  const n = LENGTH[range] / step;
  const end = (Math.floor(now / step) + 1) * step;
  const start = end - n * step;
  const perHour = spec.spikeLastHourUsd ? (spend.cost_usd - spec.spikeLastHourUsd) / 23 : spend.cost_usd / 24;
  const spikeShare = spec.spikeLastHourUsd ?? perHour;
  const total = range === "24h" ? spend.cost_usd : range === "1h" ? spikeShare : range === "6h" ? spikeShare + 5 * perHour : spend.cost_usd * 6.6;
  const rand = seeded(seed);
  const weights = Array.from({ length: n }, () => 0.6 + 0.8 * rand());
  // The last hour gets its share (all of it for the 1-hour range); the rest is spread over the others.
  const recentN = range === "1h" ? n : Math.min(n, Math.max(1, Math.round(3600 / step)));
  const recentTotal = range === "1h" ? total : spikeShare;
  const groups: [number, number, number][] = [
    [0, n - recentN, total - recentTotal],
    [n - recentN, n, recentTotal],
  ];
  const points: Series["points"] = [];
  for (const [from, to, amount] of groups) {
    const sum = weights.slice(from, to).reduce((x, y) => x + y, 0);
    for (let i = from; i < to; i += 1) points.push([start + i * step, round6(((weights[i] ?? 0) / sum) * amount)]);
  }
  let usual: Series["usual"] = null;
  if (spend.usual_cost_usd !== null && range !== "7d") {
    const u = (spend.usual_cost_usd * LENGTH[range]) / 86_400 / n;
    usual = points.map(([ts]) => [ts, round6(u * 0.7), round6(u * 1.3)]);
  }
  return {
    metric: "ai_cost_usd",
    unit: "usd",
    step_s: step,
    points,
    usual,
    markers: markers.filter((m) => m.ts >= start && m.ts < end),
  };
}

export function aiFixture(now: number, summary: Summary, seed: number, spec: AiSpec, traffic: Traffic): AiFixture {
  const spend = summary.vitals.ai_spend;
  const markers = summary.changes.filter((c) => c.kind === "prompt_version").map((c) => ({ ts: c.ts, label: c.label }));
  const byCost = (a: { cost_usd: number }, b: { cost_usd: number }) => b.cost_usd - a.cost_usd; // like the server
  const ai: AiUsage = {
    app: summary.app,
    env: summary.env,
    range: "24h",
    generated_at: now,
    spend,
    by_model: spec.models.map(([provider, name, calls, cost, typical, failed]) => ({
      name,
      provider,
      calls: Math.round(spend.calls * calls),
      cost_usd: round6(spend.cost_usd * cost),
      typical_ms: typical,
      failed,
      approx: true,
    })).sort(byCost),
    by_prompt_version: spec.versions.map(([name, calls, cost, typical, failed]) => ({
      name,
      provider: null,
      calls: Math.round(spend.calls * calls),
      cost_usd: round6(spend.cost_usd * cost),
      typical_ms: typical,
      failed,
      approx: true,
    })).sort(byCost),
    expensive: traffic.rows
      .filter((r) => r.ai_cost_usd !== null)
      .sort((a, b) => (b.ai_cost_usd ?? 0) - (a.ai_cost_usd ?? 0) || b.ts - a.ts)
      .slice(0, 5)
      .map((r) => ({
        trace_id: r.trace_id,
        ts: r.ts,
        what: `${r.method} ${r.route}`,
        calls: r.ai_calls,
        cost_usd: r.ai_cost_usd ?? 0,
        model: traffic.stories[r.trace_id]?.headline.model ?? "",
      })),
  };
  const series = Object.fromEntries(
    (Object.keys(STEP) as Range[]).map((r) => [r, costSeries(now, r, spend, seed, spec, markers)]),
  ) as Record<Range, Series>;
  return { ai, series };
}

/** The usual mix for job-hunter: one big model does most of the work; v4 replaced v3 three hours ago. */
export const JOB_HUNTER: AiSpec = {
  models: [
    ["groq", "llama-3.3-70b", 0.82, 0.93, 1900, 2],
    ["groq", "llama-3.1-8b-instant", 0.18, 0.07, 420, 0],
  ],
  versions: [
    ["v4", 0.14, 0.15, 1950, 0],
    ["v3", 0.86, 0.85, 1880, 2],
  ],
};
