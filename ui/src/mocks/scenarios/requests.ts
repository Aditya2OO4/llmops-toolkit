// Request rows and request stories for the fixtures. Deterministic (seeded), shaped like what the
// server returns: step names from the glossary, AI step detail "model: N tokens in, M out, $cost".
import type { RequestRow, RequestStory } from "../../api/models";
import { seeded } from "./lib";
import { ID } from "./maps";

interface Ai {
  ms: number;
  input: number;
  output: number;
  cost: number;
  model: string;
  provider: string;
}

export interface Kind {
  route: string;
  method: string;
  status: number;
  totalMs: number;
  dbMs?: number;
  ai?: Ai;
  task?: string;
  logs?: [number, string, string][]; // [offset ms, level, message]
}

export interface Batch {
  kind: Kind;
  count: number;
  minutesAgo: [number, number]; // spread over [newest, oldest] minutes ago
}

export interface Traffic {
  rows: RequestRow[];
  stories: Record<string, RequestStory>;
}

const GROQ = { model: "llama-3.3-70b", provider: "groq" };

export const KINDS = {
  apply: {
    route: "/apply",
    method: "POST",
    status: 200,
    totalMs: 2400,
    dbMs: 30,
    ai: { ms: 2100, input: 812, output: 240, cost: 0.0004, ...GROQ },
    task: "score_resume",
    logs: [
      [50, "INFO", "scoring resume"],
      [1080, "INFO", "asked the model to score the resume"],
      [2350, "INFO", "score saved"],
    ],
  },
  search: {
    route: "/search",
    method: "GET",
    status: 200,
    totalMs: 1600,
    dbMs: 40,
    ai: { ms: 1200, input: 420, output: 90, cost: 0.0002, ...GROQ },
  },
  jobs: { route: "/jobs", method: "GET", status: 200, totalMs: 90, dbMs: 25 },
  applyFails: {
    route: "/apply",
    method: "POST",
    status: 500,
    totalMs: 310,
    dbMs: 25,
    logs: [[290, "ERROR", "could not reach the resume parser: connection refused"]],
  },
  searchSlow: {
    route: "/search",
    method: "GET",
    status: 200,
    totalMs: 9800,
    dbMs: 40,
    ai: { ms: 9300, input: 430, output: 95, cost: 0.0002, ...GROQ },
  },
  ask: {
    route: "/ask",
    method: "POST",
    status: 200,
    totalMs: 1300,
    ai: { ms: 1100, input: 650, output: 180, cost: 0.0003, ...GROQ },
  },
} satisfies Record<string, Kind>;

/** Same money text as the server's story detail: "$0.0004", "$0.12". */
function money(usd: number): string {
  return usd >= 0.01 ? `$${usd.toFixed(2)}` : `$${usd.toFixed(4).replace(/0+$/, "").replace(/\.$/, "")}`;
}

/** The App map steps (maps.ts) that these fixture requests belong to. */
const ENDPOINT_STEP: Record<string, string> = {
  "POST /apply": ID.apply,
  "GET /search": ID.search,
  "GET /jobs": ID.jobs,
  "POST /ask": ID.ask,
};
const AI_STEP: Record<string, string> = { "/apply": ID.score, "/search": ID.rank, "/ask": ID.answer };

const hex = (n: number, width: number) => n.toString(16).padStart(width, "0").slice(-width);

/** One request story. `scale` stretches every duration (real requests vary). */
export function story(id: string, ts: number, app: string, env: string, k: Kind, scale = 1): RequestStory {
  const total = Math.round(k.totalMs * scale);
  const root = id.slice(16);
  const steps: RequestStory["steps"] = [
    {
      span_id: root,
      parent_id: null,
      offset_ms: 0,
      duration_ms: total,
      kind: "http_server",
      label: "Your app received the request",
      detail: `${k.method} ${k.route}`,
      status: k.status >= 500 ? "error" : "ok",
      step_id: ENDPOINT_STEP[`${k.method} ${k.route}`],
    },
  ];
  let at = 100;
  if (k.dbMs) {
    steps.push({
      span_id: hex(parseInt(root.slice(-8), 16) + 1, 16),
      parent_id: root,
      offset_ms: at,
      duration_ms: k.dbMs,
      kind: "db",
      label: "Looked something up in the database",
      detail: k.route === "/apply" ? "SELECT resumes" : "SELECT jobs",
      status: "ok",
      step_id: ID.select,
    });
    at += 100;
  }
  const aiMs = k.ai ? Math.round(k.ai.ms * scale) : 0;
  if (k.ai) {
    steps.push({
      span_id: hex(parseInt(root.slice(-8), 16) + 2, 16),
      parent_id: root,
      offset_ms: at,
      duration_ms: aiMs,
      kind: "llm",
      label: "Asked the AI model",
      detail: `${k.ai.model}: ${k.ai.input.toLocaleString("en-US")} tokens in, ${k.ai.output.toLocaleString("en-US")} out, ${money(k.ai.cost)}`,
      status: "ok",
      step_id: AI_STEP[k.route],
    });
    at += aiMs;
  }
  if (k.task) {
    steps.push({
      span_id: hex(parseInt(root.slice(-8), 16) + 3, 16),
      parent_id: root,
      offset_ms: at,
      duration_ms: 20,
      kind: "task",
      label: "Ran a background job",
      detail: k.task,
      status: "ok",
      step_id: ID.email,
    });
  }
  return {
    trace_id: id,
    app,
    env,
    started_at: ts,
    total_ms: total,
    outcome: k.status >= 500 ? "failed" : "ok",
    http: { method: k.method, route: k.route, status: k.status },
    headline: {
      ai_ms: aiMs,
      ai_share: total ? Math.round((aiMs / total) * 10_000) / 10_000 : 0,
      model: k.ai?.model ?? null,
      provider: k.ai?.provider ?? null,
    },
    ai: {
      calls: k.ai ? 1 : 0,
      input_tokens: k.ai?.input ?? 0,
      output_tokens: k.ai?.output ?? 0,
      cost_usd: k.ai?.cost ?? 0,
    },
    steps,
    logs: (k.logs ?? []).map(([offset, level, message]) => ({
      ts: ts + (offset * scale) / 1000,
      offset_ms: Math.round(offset * scale),
      level,
      message,
    })),
    raw: {
      spans: steps.map((s) => ({
        trace_id: id,
        span_id: s.span_id,
        parent_id: s.parent_id,
        service: app,
        env,
        name: s.kind === "http_server" ? s.detail : s.detail || s.label,
        kind: s.kind,
        start_ts: ts + s.offset_ms / 1000,
        duration_ms: s.duration_ms,
        status: s.status,
        attrs: s.kind === "http_server" ? { "http.route": k.route, "http.method": k.method, "http.status": k.status } : {},
      })),
    },
  };
}

function row(s: RequestStory): RequestRow {
  return {
    trace_id: s.trace_id,
    ts: s.started_at,
    method: s.http?.method ?? "",
    route: s.http?.route ?? "",
    status: s.http?.status ?? null,
    duration_ms: s.total_ms,
    outcome: s.outcome,
    ai_calls: s.ai.calls,
    ai_cost_usd: s.ai.calls ? s.ai.cost_usd : null,
  };
}

/** Rows (newest first) and stories for some batches; `pinned` stories are added as written. */
export function traffic(now: number, app: string, env: string, seed: number, batches: Batch[], pinned: RequestStory[] = []): Traffic {
  const rand = seeded(seed);
  const all = [...pinned];
  let n = 0;
  for (const b of batches) {
    for (let i = 0; i < b.count; i += 1) {
      n += 1;
      const [newest, oldest] = b.minutesAgo;
      const ago = newest + ((oldest - newest) * (i + rand())) / b.count;
      const id = hex(seed, 8) + hex(n, 8) + hex(Math.floor(rand() * 2 ** 32), 8) + hex(seed * 7919 + n, 8);
      all.push(story(id, Math.floor(now - ago * 60), app, env, b.kind, 0.8 + 0.4 * rand()));
    }
  }
  all.sort((a, b) => b.started_at - a.started_at);
  return { rows: all.map(row), stories: Object.fromEntries(all.map((s) => [s.trace_id, s])) };
}

/** The request story from the product mockup (PRODUCT_UX 5.4): 2.4 s, 2.1 s of it the AI. */
export const KNOWN_TRACE = "4bf92f3577b34da6a3ce929d0e0e4736";
