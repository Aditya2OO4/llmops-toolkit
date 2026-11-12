// App map fixtures (docs/APP_MAP.md, API amendment U-1). Step ids are the real ones: "st_" + the first 12 hex
// characters of sha1(kind + "\n" + key), so the server's `step_key` tests and these goldens agree.
// The numbers follow the scenario's own request kinds (requests.ts): /apply asks the model and queues a job.
import type { AppMap, MapEdge, MapStep } from "../../api/models";

export type MapVariant = "ok" | "degraded" | "costly" | "quiet";

const ID = {
  apply: "st_407b8864ea7f", // http_server "POST /apply"
  search: "st_2bf846b3ee68", // http_server "GET /search"
  jobs: "st_a16da1ea552f", // http_server "GET /jobs"
  select: "st_61dd9594ccca", // db "SELECT"
  score: "st_37bdcc855e2d", // llm "job_hunter.pipeline.score_resume"
  rank: "st_2752a5a19458", // llm "job_hunter.pipeline.rank_jobs"
  email: "st_007e85150620", // task "email_result"
  ask: "st_8a9676b1a949", // http_server "POST /ask"
  answer: "st_7ba772158b31", // llm "research_agent.agent.answer"
};

const KIND_LABEL = {
  http_server: "Your app received the request",
  db: "Looked something up in the database",
  llm: "Asked the AI model",
  task: "Ran a background job",
} as const;

const round6 = (v: number) => Math.round(v * 1e6) / 1e6;

type Fields = Omit<MapStep, "kind_label" | "first_seen" | "last_seen" | "approx" | "last_failure"> &
  Partial<Pick<MapStep, "last_failure">> & { kind: keyof typeof KIND_LABEL };

function step(now: number, lastSeenAgoS: number, f: Fields): MapStep {
  return {
    ...f,
    kind_label: KIND_LABEL[f.kind],
    approx: f.typical_ms !== null,
    last_failure: f.last_failure ?? null,
    first_seen: now - 9 * 86_400,
    last_seen: now - lastSeenAgoS,
  };
}

const code = (now: number, fn: string, file: string, line: number) => ({ function: fn, file, line, seen_at: now - 300 });

/** job-hunter: three endpoints, one database lookup, two AI steps and one background job. */
export function jobHunterMap(now: number, env: string, requests: number, variant: MapVariant, lastSeenAgoS = 60): AppMap {
  const degraded = variant === "degraded";
  const costly = variant === "costly";
  const quiet = variant === "quiet";
  const scale = quiet ? 0.4 : 1;
  const n = (v: number) => Math.round(v * scale);
  const scoreCost = round6(costly ? 1.84 : n(560) * 0.0004);
  const rankCost = round6(n(380) * 0.0002);
  const steps = [
    step(now, lastSeenAgoS, {
      id: ID.score, kind: "llm", title: "score_resume", detail: "llama-3.3-70b", entry: false,
      code: code(now, "job_hunter.pipeline.score_resume", "job_hunter/pipeline.py", 74),
      calls: n(560), previous_calls: n(530), failed: degraded ? 41 : 0, failed_ratio: degraded ? 0.0732 : 0,
      previous_failed_ratio: 0, typical_ms: degraded ? 3300 : 2100, previous_typical_ms: 2050, time_share: 0.62,
      cost_usd: scoreCost, previous_cost_usd: round6(n(530) * 0.0004), cost_below_usd: 0,
      last_failure: degraded ? { ts: now - 240, trace_id: "4bf92f3577b34da6a3ce929d0e0e4736", error_type: "rate_limit" } : null,
    }),
    step(now, lastSeenAgoS, {
      id: ID.rank, kind: "llm", title: "rank_jobs", detail: "llama-3.3-70b", entry: false,
      code: code(now, "job_hunter.pipeline.rank_jobs", "job_hunter/pipeline.py", 131),
      calls: n(380), previous_calls: n(361), failed: 0, failed_ratio: 0, previous_failed_ratio: 0,
      typical_ms: 1200, previous_typical_ms: 1180, time_share: 0.19, cost_usd: rankCost,
      previous_cost_usd: round6(n(361) * 0.0002), cost_below_usd: 0,
    }),
    step(now, lastSeenAgoS, {
      id: ID.apply, kind: "http_server", title: "POST /apply", detail: null, entry: true,
      code: code(now, "job_hunter.api.apply", "job_hunter/api.py", 42),
      calls: n(560), previous_calls: n(530), failed: degraded ? 67 : 0, failed_ratio: degraded ? 0.1196 : 0,
      previous_failed_ratio: 0.004, typical_ms: degraded ? 3900 : 2400, previous_typical_ms: 2350, time_share: 0.06,
      cost_usd: 0, previous_cost_usd: 0, cost_below_usd: scoreCost,
      last_failure: degraded ? { ts: now - 90, trace_id: "9a3c1f0e7b2d4c58a6e1f3b0d2c4a5e7", error_type: "RateLimitError" } : null,
    }),
    step(now, lastSeenAgoS, {
      id: ID.search, kind: "http_server", title: "GET /search", detail: null, entry: true,
      code: code(now, "job_hunter.api.search", "job_hunter/api.py", 88),
      calls: n(380), previous_calls: n(361), failed: 0, failed_ratio: 0, previous_failed_ratio: 0,
      typical_ms: 1600, previous_typical_ms: 1570, time_share: 0.02, cost_usd: 0, previous_cost_usd: 0, cost_below_usd: rankCost,
    }),
    step(now, lastSeenAgoS, {
      id: ID.jobs, kind: "http_server", title: "GET /jobs", detail: null, entry: true,
      code: code(now, "job_hunter.api.jobs", "job_hunter/api.py", 117),
      calls: n(300), previous_calls: n(288), failed: 0, failed_ratio: 0, previous_failed_ratio: 0,
      typical_ms: 120, previous_typical_ms: 118, time_share: 0.04, cost_usd: 0, previous_cost_usd: 0, cost_below_usd: 0,
    }),
    step(now, lastSeenAgoS, {
      id: ID.select, kind: "db", title: "SELECT", detail: null, entry: false, code: null,
      calls: n(860), previous_calls: n(818), failed: 0, failed_ratio: 0, previous_failed_ratio: 0,
      typical_ms: 35, previous_typical_ms: 34, time_share: 0.04, cost_usd: 0, previous_cost_usd: 0, cost_below_usd: 0,
    }),
    step(now, lastSeenAgoS, {
      id: ID.email, kind: "task", title: "email_result", detail: null, entry: false,
      code: code(now, "job_hunter.tasks.email_result", "job_hunter/tasks.py", 19),
      calls: n(560), previous_calls: n(530), failed: 0, failed_ratio: 0, previous_failed_ratio: 0,
      typical_ms: 600, previous_typical_ms: 590, time_share: 0.03, cost_usd: 0, previous_cost_usd: 0, cost_below_usd: 0,
    }),
  ];
  const edges: MapEdge[] = [
    { from: ID.apply, to: ID.score, calls: n(560), failed: degraded ? 41 : 0 },
    { from: ID.apply, to: ID.select, calls: n(560), failed: 0 },
    { from: ID.apply, to: ID.email, calls: n(560), failed: 0 },
    { from: ID.search, to: ID.rank, calls: n(380), failed: 0 },
    { from: ID.jobs, to: ID.select, calls: n(300), failed: 0 },
  ];
  return {
    app: "job-hunter",
    env,
    range: "24h",
    generated_at: now,
    state: "ok",
    requests,
    highlights: { slowest: ID.score, costliest: ID.score, failing: degraded ? ID.apply : null },
    steps,
    edges,
    hidden: { steps: 0, edges: 0 },
    explain_available: false,
  };
}

/** research-agent: a new app with little history, so nothing is compared with "before" yet. */
export function researchAgentMap(now: number, env: string, requests: number): AppMap {
  const young = { previous_calls: null, previous_failed_ratio: null, previous_typical_ms: null, previous_cost_usd: null };
  const steps = [
    step(now, 90, {
      id: ID.answer, kind: "llm", title: "answer", detail: "llama-3.3-70b", entry: false,
      code: code(now, "research_agent.agent.answer", "research_agent/agent.py", 28),
      calls: 290, failed: 0, failed_ratio: 0, typical_ms: 1100, time_share: 0.85, cost_usd: 0.21, cost_below_usd: 0,
      ...young,
    }),
    step(now, 90, {
      id: ID.ask, kind: "http_server", title: "POST /ask", detail: null, entry: true,
      code: code(now, "research_agent.api.ask", "research_agent/api.py", 14),
      calls: 310, failed: 0, failed_ratio: 0, typical_ms: 450, time_share: 0.15, cost_usd: 0, cost_below_usd: 0.21,
      ...young,
    }),
  ];
  return {
    app: "research-agent",
    env,
    range: "24h",
    generated_at: now,
    state: "ok",
    requests,
    highlights: { slowest: ID.answer, costliest: ID.answer, failing: null },
    steps,
    edges: [{ from: ID.ask, to: ID.answer, calls: 290, failed: 0 }],
    hidden: { steps: 0, edges: 0 },
    explain_available: false,
  };
}
