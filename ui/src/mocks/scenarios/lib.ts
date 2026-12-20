// Helpers for deterministic fixtures. Every scenario is a pure function of `now` (epoch seconds),
// so screenshots are stable and the golden files in docs/ui-api-examples never drift.
import type { Advanced, AppMap, AppsResponse, CodeMapAnswer, Insight, RequestRow, RequestStory, SetupStatus, Summary } from "../../api/models";
import type { AiFixture } from "./ai";
import type { QualityFixture } from "./quality";

export type ScenarioName =
  | "healthy"
  | "degraded"
  | "cost-spike"
  | "quality-regression"
  | "silent"
  | "unusual-visitors"
  | "empty"
  | "error";

export interface AppInsights {
  open: Insight[]; // not snoozed first, most severe first (what GET /insights?status=open returns)
  resolved: Insight[];
}

export interface ScenarioData {
  apps: AppsResponse;
  setup: SetupStatus;
  summaries: Record<string, Summary>;
  insights: Record<string, AppInsights>;
  requests: Record<string, RequestRow[]>; // every row for the app, newest first; the mock API filters
  stories: Record<string, RequestStory>; // by trace id
  ai: Record<string, AiFixture>; // AI usage (24 h) and the cost series for every range
  quality: Record<string, QualityFixture>; // versions and every comparison; apps without evals have none
  advanced: Advanced; // component health and links on the Advanced page
  maps: Record<string, AppMap>; // the App map (24 h) for every app
  code_maps?: Record<string, CodeMapAnswer>; // the "All code" view; an app without one answers "off"
}

export type Scenario =
  | { kind: "data"; data: ScenarioData }
  | { kind: "error"; error: { error: { code: "server_error"; message: string } } };

/** Small seeded PRNG (mulberry32): same seed, same numbers, on every machine. */
export function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export const minuteOf = (now: number) => Math.floor(now / 60) * 60;

interface PulseOptions {
  seed: number;
  perMinute: number;
  failing?: (i: number) => boolean; // i = 0 (oldest) .. 59 (newest)
  slow?: (i: number) => boolean;
  silent?: (i: number) => boolean;
}

export function pulse(now: number, o: PulseOptions): Summary["pulse"] {
  const rand = seeded(o.seed);
  const end = minuteOf(now);
  const counts = { normal: 0, failing: 0, slow: 0, silent: 0 };
  const minutes = Array.from({ length: 60 }, (_, i) => {
    const ts = end - (59 - i) * 60;
    const r = rand();
    if (o.silent?.(i)) {
      counts.silent += 1;
      return { ts, requests: 0, failed: 0, slow: false };
    }
    const requests = Math.max(1, Math.round(o.perMinute * (0.6 + 0.8 * r)));
    const failing = o.failing?.(i) ?? false;
    const failed = failing ? Math.max(2, Math.round(requests * 0.12)) : 0;
    const slow = !failing && (o.slow?.(i) ?? false);
    counts[failing ? "failing" : slow ? "slow" : "normal"] += 1;
    return { ts, requests, failed, slow };
  });
  return { minutes, summary: counts };
}

export function setup(now: number, apps: string[], events: number): SetupStatus {
  return {
    server_url: "http://localhost:8765",
    api_key_hint: "dev-...me",
    api_key: "dev-demo-key-not-real-me",
    events_total: events,
    first_event_at: events ? now - 6 * 86400 : null,
    apps_seen: apps,
    version: "0.1.0",
    beacon_key: "demo0beacon0key0notreal",
    interactions_total: 0,
  };
}

export function appsList(now: number, rows: [string, string, number, AppsResponse["items"][number]["state"]][]): AppsResponse {
  return {
    items: rows.map(([app, env, quietS, state]) => ({
      app,
      env,
      envs: [env],
      last_event_at: now - quietS,
      state,
    })),
    next_cursor: null,
  };
}

type InsightInput = Pick<Insight, "id" | "rule_id" | "severity" | "title" | "why_it_matters" | "what_to_check" | "how_decided"> & {
  startedMinAgo: number;
  numbers: Record<string, number>;
  links: Insight["evidence"]["links"];
  resolvedMinAgo?: number; // set for a resolved finding
  snoozedForMin?: number; // set for a snoozed finding: minutes until it shows again
};

/** A finding. Open ones were seen by the last evaluation, 30 seconds ago. */
export function insight(now: number, app: string, env: string, i: InsightInput): Insight {
  return {
    id: i.id,
    rule_id: i.rule_id,
    app,
    env,
    severity: i.severity,
    status: i.resolvedMinAgo === undefined ? "open" : "resolved",
    first_seen: now - i.startedMinAgo * 60,
    last_seen: i.resolvedMinAgo === undefined ? now - 30 : now - i.resolvedMinAgo * 60,
    snoozed_until: i.snoozedForMin === undefined ? null : now + i.snoozedForMin * 60,
    title: i.title,
    why_it_matters: i.why_it_matters,
    what_to_check: i.what_to_check,
    evidence: { numbers: i.numbers, links: i.links },
    how_decided: i.how_decided,
  };
}

/** The Needs attention lists for one app: Overview shows the first three not snoozed. */
export function appInsights(open: Insight[], resolved: Insight[] = []): AppInsights {
  const shown = open.filter((i) => i.snoozed_until === null);
  return { open: [...shown, ...open.filter((i) => i.snoozed_until !== null)], resolved };
}

/** A healthy-looking summary; scenarios override the parts that differ. */
export function baseSummary(now: number, app: string, env: string, seed: number): Summary {
  return {
    app,
    env,
    range: "24h",
    generated_at: now,
    verdict: { level: "ok", top_insight_id: null, silent_minutes: null },
    requests_total: 1240,
    pulse: pulse(now, { seed, perMinute: 14 }),
    vitals: {
      reliability: { ok_ratio: 0.992, previous_ok_ratio: 0.989, requests: 1240 },
      speed: { typical_ms: 800, slow_ms: 3100, usual_typical_ms: 700, usual_slow_ms: 2900, approx: true },
      ai_spend: { cost_usd: 1.42, per_request_usd: 0.0041, usual_cost_usd: 1.1, calls: 1180 },
      quality: { score: 87, previous_score: 86, version: "v4", previous_version: "v3", kind: "test_run" },
    },
    insights: [],
    changes: [{ ts: minuteOf(now) - 3 * 3600, kind: "prompt_version", label: "Prompt version v4 started being used" }],
  };
}

/** The Advanced page: the default (core) stack, or `llmops up --advanced` with all tools working. */
export function advancedInfo(mode: "core" | "advanced", lokiProblem = false): Advanced {
  const server = "http://localhost:8765";
  const tool = (name: "loki" | "prometheus" | "grafana") => {
    if (mode === "core") return { name, state: "not_running" as const, optional: true, detail: "ConnectError" };
    if (name === "loki" && lokiProblem) return { name, state: "down" as const, optional: true, detail: "HTTP 503" };
    return { name, state: "ok" as const, optional: true, detail: null };
  };
  return {
    version: "0.1.0",
    server_url: server,
    components: [{ name: "database", state: "ok", optional: false, detail: null }, tool("loki"), tool("prometheus"), tool("grafana")],
    links: [
      ...(mode === "advanced" ? [{ kind: "grafana" as const, url: "http://127.0.0.1:3000" }] : []),
      { kind: "metrics", url: `${server}/metrics` },
      { kind: "api_docs", url: `${server}/docs` },
    ],
  };
}
