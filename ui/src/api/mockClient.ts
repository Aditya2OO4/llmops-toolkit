// Mock API for the demo build and for screenshots: serves the scenario fixtures, never the network.
import { isScenario, SCENARIOS, type ScenarioName } from "../mocks/scenarios";
import { pulse } from "../mocks/scenarios/lib";
import { offCodeMap } from "../mocks/scenarios/codeMaps";
import { emptyMap, limitMap, MAP_SHAPES, withShape, type MapShape } from "../mocks/scenarios/maps";
import { ApiError, type AlertSettings, type Api, type Insight, type SendLogResponse, type Summary } from "./models";

const KEY = "llmops.scenario";
const DAY_S = 86_400;

export function currentScenario(): ScenarioName {
  const fromUrl = new URLSearchParams(window.location.search).get("scenario");
  if (isScenario(fromUrl)) {
    try {
      sessionStorage.setItem(KEY, fromUrl);
    } catch {
      // storage can be blocked; the URL still works
    }
    return fromUrl;
  }
  try {
    const stored = sessionStorage.getItem(KEY);
    if (isScenario(stored)) return stored;
  } catch {
    // ignore
  }
  return "healthy";
}

const MAP_KEY = "llmops.map";

/** `?map=big|learning|endpoints-only|old-sdk` shows another shape of the App map (demo and screenshots only). */
export function currentMapShape(): MapShape {
  const fromUrl = new URLSearchParams(window.location.search).get("map");
  const valid = (v: string | null): v is MapShape => v !== null && (MAP_SHAPES as string[]).includes(v);
  if (valid(fromUrl)) {
    try {
      sessionStorage.setItem(MAP_KEY, fromUrl);
    } catch {
      // storage can be blocked; the URL still works
    }
    return fromUrl;
  }
  try {
    const stored = sessionStorage.getItem(MAP_KEY);
    if (valid(stored)) return stored;
  } catch {
    // ignore
  }
  return "ok";
}

// Building a scenario (stories, cost series, quality comparisons) is real work on a phone; the demo
// reuses it for a minute (screens poll every 5 s; a minute-old fake "now" is fine for a demo).
let cache: { key: string; value: ReturnType<(typeof SCENARIOS)[ScenarioName]> } | null = null;

function data() {
  const name = currentScenario();
  const key = `${name}:${Math.floor(Date.now() / 60_000)}`;
  if (cache?.key !== key) cache = { key, value: SCENARIOS[name](Date.now() / 1000) };
  const scenario = cache.value;
  if (scenario.kind === "error") throw new ApiError("network", scenario.error.error.message);
  return scenario.data;
}

// Snoozes made in the demo last until the page is reloaded (the real server stores them).
const snoozed = new Map<string, number>();

/** A fixture finding with the demo's own snoozes applied. */
function withSnooze(i: Insight): Insight {
  const until = snoozed.get(i.id);
  return until === undefined ? i : { ...i, snoozed_until: until };
}

// Guard findings the demo visitor chose to ignore; they disappear until the page is reloaded.
const ignoredIds = new Set<string>();

// Guard alerts in the demo: kept in memory until the page is reloaded; nothing is ever sent.
const OFF: AlertSettings = {
  enabled: false,
  scope: "guard",
  webhook_set: false,
  webhook_hint: "",
  webhook_secret_set: false,
  emails: [],
  quiet_enabled: false,
  quiet_start: 22,
  quiet_end: 7,
  quiet_allow_action: false,
  utc_offset_min: 0,
  digest_hour: 9,
  email_available: true,
  updated_at: null,
};
const alertSettings = new Map<string, AlertSettings>();
const alertSends: SendLogResponse["items"] = [];

const isSnoozed = (i: Insight, now: number) => i.snoozed_until !== null && i.snoozed_until > now;

function noData(app: string, range: Summary["range"]): Summary {
  const now = Date.now() / 1000;
  return {
    app,
    env: "local",
    range,
    generated_at: now,
    verdict: { level: "no_data", top_insight_id: null, silent_minutes: null },
    requests_total: 0,
    pulse: pulse(now, { seed: 1, perMinute: 0, silent: () => true }),
    vitals: {
      reliability: { ok_ratio: null, previous_ok_ratio: null, requests: 0 },
      speed: { typical_ms: null, slow_ms: null, usual_typical_ms: null, usual_slow_ms: null, approx: true },
      ai_spend: { cost_usd: 0, per_request_usd: null, usual_cost_usd: null, calls: 0 },
      quality: null,
    },
    insights: [],
    changes: [],
  };
}

export const mockApi: Api = {
  apps: async () => data().apps,
  setupStatus: async () => data().setup,
  summary: async (app, { range }) => {
    const found = data().summaries[app];
    if (!found) return noData(app, range);
    const now = Date.now() / 1000;
    const insights = found.insights.map(withSnooze).filter((i) => !isSnoozed(i, now) && !ignoredIds.has(i.id));
    let verdict = found.verdict;
    // The top finding was snoozed: like the server, the verdict follows what is left.
    const busy = verdict.level === "attention" || verdict.level === "critical";
    if (busy && !insights.some((i) => i.id === verdict.top_insight_id)) {
      const next = insights[0];
      verdict = next
        ? { level: "attention", top_insight_id: next.id, silent_minutes: null }
        : { level: "ok", top_insight_id: null, silent_minutes: null };
    }
    return { ...found, range, insights, verdict };
  },
  insights: async (app, { status }) => {
    const lists = data().insights[app];
    const now = Date.now() / 1000;
    const items = (lists?.[status] ?? []).filter((i) => status === "resolved" || !ignoredIds.has(i.id)).map(withSnooze);
    // Same order as the server: not snoozed first, the rest keep their order.
    items.sort((a, b) => Number(isSnoozed(a, now)) - Number(isSnoozed(b, now)));
    return { items, next_cursor: null };
  },
  snooze: async (app, id) => {
    const found = data().insights[app]?.open.find((i) => i.id === id);
    if (!found) throw new ApiError("http", "There is no open finding with this id for this app.", 404, "not_found");
    snoozed.set(id, Date.now() / 1000 + DAY_S);
    return withSnooze(found);
  },
  requests: async (app, { range, tab, route, limit }) => {
    const since = Date.now() / 1000 - RANGE_S[range];
    let rows = (data().requests[app] ?? []).filter((r) => r.ts >= since && (!route || r.route === route));
    if (tab === "failed") rows = rows.filter((r) => r.outcome === "failed");
    // Same order as the server: slowest first, otherwise newest first.
    if (tab === "slowest") rows = [...rows].sort((a, b) => b.duration_ms - a.duration_ms);
    return { items: rows.slice(0, limit), next_cursor: rows.length > limit ? String(limit) : null, total: rows.length };
  },
  ai: async (app, { range }) => {
    const found = data().ai[app];
    if (!found) return emptyAi(app, range);
    // The fixture is for 24 hours; other ranges scale the spend like the chart does.
    const scale = RANGE_S[range] / DAY_S;
    const spend = found.ai.spend;
    const scaled = {
      ...spend,
      cost_usd: Math.round(found.series[range].points.reduce((sum, [, v]) => sum + (v ?? 0), 0) * 1e6) / 1e6,
      calls: Math.round(spend.calls * scale),
      usual_cost_usd: spend.usual_cost_usd === null ? null : Math.round(spend.usual_cost_usd * scale * 1e6) / 1e6,
    };
    return { ...found.ai, range, spend: range === "24h" ? spend : scaled };
  },
  series: async (app, { range, metric }) => {
    const found = data().ai[app];
    if (metric === "ai_cost_usd" && found) return found.series[range];
    return { metric, unit: "usd", step_s: 3600, points: [], usual: null, markers: [] };
  },
  codeMap: async (app, { env, range }) => {
    const found = data().code_maps?.[app];
    if (!found) return offCodeMap(app, env ?? "production", range, Date.now() / 1000);
    return { ...found, range };
  },
  appMap: async (app, { env, range, limit }) => {
    const found = data().maps[app];
    if (!found) return emptyMap(app, env ?? "production", range, Date.now() / 1000);
    const shaped = withShape({ ...found, range }, currentMapShape(), Date.now() / 1000);
    return limitMap(shaped, limit ?? 60);
  },
  qualityVersions: async (app) => data().quality[app]?.versions ?? { app, items: [] },
  compare: async (app, query) => {
    const fx = data().quality[app];
    // Same defaults as the server: after = newest version, before = the one before it.
    const order = fx?.versions.items.map((v) => v.version) ?? [];
    const b = query.b ?? order[0];
    const a = query.a ?? order.find((v) => v !== b);
    const found = fx?.compare[`${a}|${b}`];
    if (!found) throw new ApiError("http", "Two different prompt versions with test results are needed.", 404, "not_found");
    return found;
  },
  changes: async (app, { range }) => {
    const summary = data().summaries[app];
    const since = Date.now() / 1000 - RANGE_S[range];
    const items = (summary?.changes ?? []).filter((c) => c.ts >= since);
    return { app, env: summary?.env ?? "local", range, items };
  },
  advanced: async () => data().advanced,
  ignoreClient: async (app, { client, route }) => {
    for (const i of data().insights[app]?.open ?? []) {
      const links = i.evidence.links.filter((l) => l.query.client === client);
      if (links.length && (!route || links.some((l) => l.query.route === route))) ignoredIds.add(i.id);
    }
    return { items: [{ client, route: route ?? "", created_at: Date.now() / 1000 }], resolved: ignoredIds.size };
  },
  alerts: async (app) => alertSettings.get(app) ?? OFF,
  saveAlerts: async (app, _query, body) => {
    const old = alertSettings.get(app) ?? OFF;
    let hint = old.webhook_hint;
    let webhookSet = old.webhook_set;
    if (body.webhook_url !== undefined && body.webhook_url !== null) {
      webhookSet = body.webhook_url !== "";
      hint = webhookSet ? `${new URL(body.webhook_url).hostname}/...${body.webhook_url.slice(-4)}` : "";
    }
    const saved: AlertSettings = {
      ...old,
      ...body,
      emails: body.emails ?? [],
      scope: body.scope ?? "guard",
      webhook_set: webhookSet,
      webhook_hint: hint,
      webhook_secret_set:
        body.webhook_secret === undefined || body.webhook_secret === null
          ? old.webhook_secret_set
          : body.webhook_secret !== "",
      updated_at: Date.now() / 1000,
    };
    alertSettings.set(app, saved);
    return saved;
  },
  testAlerts: async (app) => {
    const s = alertSettings.get(app) ?? OFF;
    const channels: ("webhook" | "email")[] = [...(s.webhook_set ? (["webhook"] as const) : []), ...(s.emails.length ? (["email"] as const) : [])];
    if (!channels.length) throw new ApiError("http", "Add a webhook address or an email address first.", 400, "bad_request");
    const now = Date.now() / 1000;
    for (const channel of channels) alertSends.unshift({ ts: now, channel, kind: "test", ok: true, error: "", title: "Test message" });
    return { results: channels.map((channel) => ({ channel, ok: true, error: "" })) };
  },
  alertLog: async () => ({ items: alertSends.slice(0, 20) }),
  // The demo has no password; /login still works there, and "wrong" shows the error.
  authStatus: async () => ({ required: false, signed_in: true }),
  login: async (password) => {
    if (password === "wrong") throw new ApiError("http", "That password is not right.", 401, "unauthorized");
  },
  logout: async () => undefined,
  story: async (traceId) => {
    const found = data().stories[traceId];
    if (!found) throw new ApiError("http", "There is no request with this id. Stories are kept for 7 days.", 404, "not_found");
    return found;
  },
};

function emptyAi(app: string, range: Summary["range"]) {
  const now = Date.now() / 1000;
  return {
    app,
    env: "local",
    range,
    generated_at: now,
    spend: { cost_usd: 0, per_request_usd: null, usual_cost_usd: null, calls: 0 },
    by_model: [],
    by_prompt_version: [],
    expensive: [],
  };
}

const RANGE_S = { "1h": 3600, "6h": 6 * 3600, "24h": DAY_S, "7d": 7 * DAY_S } as const;
