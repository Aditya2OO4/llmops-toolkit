// Code map fixtures (docs/APP_MAP.md Part 2, API amendment U-2). The parts that ran take their numbers from
// the App map fixture (maps.ts), so "What ran" and "All code" tell the same story for job-hunter.
import type { AppMap, CodeEdge, CodeMapAnswer, CodeNode, CodeNodeRuntime } from "../../api/models";
import { ID } from "./maps";

const NONE: Omit<CodeNode, "id" | "type" | "label" | "summary" | "summary_source"> = {
  file: null,
  line: null,
  function: null,
  method: null,
  path: null,
  path_complete: null,
  task_name: null,
  provider: null,
  tracked: null,
  library: null,
  lines: [],
  runtime: null,
};

function status(s: CodeNodeRuntime["status"], reason: CodeNodeRuntime["reason"] = null): CodeNodeRuntime {
  return { status: s, reason, step_id: null, calls: 0, failed: 0, failed_ratio: 0, typical_ms: null, slow_ms: null, cost_usd: 0, input_tokens: 0, output_tokens: 0 };
}

function seenFrom(map: AppMap, stepId: string): CodeNodeRuntime {
  const s = map.steps.find((step) => step.id === stepId);
  if (!s) return status("never_seen");
  const ai = s.kind === "llm";
  return {
    status: "seen",
    reason: null,
    step_id: s.id,
    calls: s.calls,
    failed: s.failed,
    failed_ratio: s.failed_ratio,
    typical_ms: s.typical_ms,
    slow_ms: s.typical_ms === null ? null : Math.round(s.typical_ms * 2.6),
    cost_usd: s.cost_usd,
    input_tokens: ai ? s.calls * 840 : 0,
    output_tokens: ai ? s.calls * 120 : 0,
  };
}

type Part = Partial<CodeNode> & Pick<CodeNode, "id" | "type" | "label" | "summary">;
const part = (p: Part): CodeNode => ({ ...NONE, summary_source: "generated", ...p });
const edge = (from: string, to: string, type: CodeEdge["type"]): CodeEdge => ({ from, to, type });

const R = {
  apply: "route:job_hunter.api.apply.apply:POST /apply",
  search: "route:job_hunter.api.jobs.search:GET /search",
  jobs: "route:job_hunter.api.jobs.list_jobs:GET /jobs",
  remove: "route:job_hunter.api.jobs.delete_job:DELETE /jobs/{job_id}",
  export: "route:job_hunter.api.admin.export_all:GET /admin/export",
  email: "task:job_hunter.tasks.email_result",
  digest: "task:job_hunter.tasks.weekly_digest",
  parse: "job_hunter.pipeline.parse_resume",
  score: "job_hunter.pipeline.score_resume",
  rank: "job_hunter.pipeline.rank_jobs",
  letter: "job_hunter.letters.cover_letter",
  aiScore: "llm_call:job_hunter.pipeline.score_resume:openai",
  aiRank: "llm_call:job_hunter.pipeline.rank_jobs:openai",
  aiLetter: "llm_call:job_hunter.letters.cover_letter:anthropic",
  db: "datastore:postgres",
  http: "external_http:httpx",
};

/** job-hunter's code: five endpoints (two never ran), two background jobs (one never ran), three AI calls
 * (one outside lo.track_llm), a database and outside calls; one file that does not parse. */
export function jobHunterCodeMap(now: number, env: string, map: AppMap): CodeMapAnswer {
  const nodes: CodeNode[] = [
    part({ id: R.apply, type: "route", label: "POST /apply", file: "job_hunter/api/apply.py", line: 24, function: "job_hunter.api.apply.apply", method: "POST", path: "/apply", path_complete: true, summary: "Score a resume against a job and email the result.", summary_source: "docstring", runtime: seenFrom(map, ID.apply) }),
    part({ id: R.search, type: "route", label: "GET /search", file: "job_hunter/api/jobs.py", line: 18, function: "job_hunter.api.jobs.search", method: "GET", path: "/search", path_complete: true, summary: "Route GET /search - calls 1 function, uses postgres", runtime: seenFrom(map, ID.search) }),
    part({ id: R.jobs, type: "route", label: "GET /jobs", file: "job_hunter/api/jobs.py", line: 41, function: "job_hunter.api.jobs.list_jobs", method: "GET", path: "/jobs", path_complete: true, summary: "List the newest jobs.", summary_source: "docstring", runtime: seenFrom(map, ID.jobs) }),
    part({ id: R.remove, type: "route", label: "DELETE /jobs/{job_id}", file: "job_hunter/api/jobs.py", line: 63, function: "job_hunter.api.jobs.delete_job", method: "DELETE", path: "/jobs/{job_id}", path_complete: true, summary: "Route DELETE /jobs/{job_id} - uses postgres", runtime: status("never_seen") }),
    part({ id: R.export, type: "route", label: "GET /admin/export", file: "job_hunter/api/admin.py", line: 12, function: "job_hunter.api.admin.export_all", method: "GET", path: "/admin/export", path_complete: false, summary: "Download every application as a CSV file.", summary_source: "docstring", runtime: status("never_seen") }),
    part({ id: R.email, type: "task", label: "email_result", file: "job_hunter/tasks.py", line: 15, function: "job_hunter.tasks.email_result", task_name: "email_result", summary: "Email the score and a cover letter to the applicant.", summary_source: "docstring", runtime: seenFrom(map, ID.email) }),
    part({ id: R.digest, type: "task", label: "weekly_digest", file: "job_hunter/tasks.py", line: 40, function: "job_hunter.tasks.weekly_digest", task_name: "weekly_digest", summary: "Background task weekly_digest - calls 1 function, starts 1 background task", runtime: status("never_seen") }),
    part({ id: R.parse, type: "function", label: "parse_resume", file: "job_hunter/pipeline.py", line: 30, function: R.parse, summary: "Turn an uploaded resume into plain text.", summary_source: "docstring", runtime: status("not_joinable", "no_identity") }),
    part({ id: R.score, type: "function", label: "score_resume", file: "job_hunter/pipeline.py", line: 74, function: R.score, summary: "Function score_resume - uses openai", runtime: status("not_joinable", "no_identity") }),
    part({ id: R.rank, type: "function", label: "rank_jobs", file: "job_hunter/pipeline.py", line: 102, function: R.rank, summary: "Function rank_jobs - uses openai", runtime: status("not_joinable", "no_identity") }),
    part({ id: R.letter, type: "function", label: "cover_letter", file: "job_hunter/letters.py", line: 9, function: R.letter, summary: "Write a short cover letter for one job.", summary_source: "docstring", runtime: status("not_joinable", "no_identity") }),
    part({ id: R.aiScore, type: "llm_call", label: "openai call in score_resume", file: "job_hunter/pipeline.py", line: 81, function: R.score, provider: "openai", tracked: true, lines: [81], summary: "Calls the openai API in job_hunter.pipeline.score_resume (1 place)", runtime: seenFrom(map, ID.score) }),
    part({ id: R.aiRank, type: "llm_call", label: "openai call in rank_jobs", file: "job_hunter/pipeline.py", line: 110, function: R.rank, provider: "openai", tracked: true, lines: [110], summary: "Calls the openai API in job_hunter.pipeline.rank_jobs (1 place)", runtime: seenFrom(map, ID.rank) }),
    part({ id: R.aiLetter, type: "llm_call", label: "anthropic call in cover_letter", file: "job_hunter/letters.py", line: 15, function: R.letter, provider: "anthropic", tracked: false, lines: [15, 22], summary: "Calls the anthropic API in job_hunter.letters.cover_letter (2 places)", runtime: status("not_tracked", "not_wrapped") }),
    part({ id: R.db, type: "datastore", label: "PostgreSQL", file: "job_hunter/api/apply.py", line: 31, library: "postgres", summary: "PostgreSQL, used by 5 functions", runtime: status("not_joinable", "no_identity") }),
    part({ id: R.http, type: "external_http", label: "HTTP calls (httpx)", file: "job_hunter/api/admin.py", line: 20, library: "httpx", summary: "Outside HTTP calls with httpx, used by 2 functions", runtime: status("not_joinable", "no_identity") }),
  ];
  const edges: CodeEdge[] = [
    edge(R.apply, R.parse, "calls"),
    edge(R.apply, R.score, "calls"),
    edge(R.apply, R.email, "enqueues"),
    edge(R.apply, R.db, "uses"),
    edge(R.search, R.rank, "calls"),
    edge(R.search, R.db, "uses"),
    edge(R.jobs, R.db, "uses"),
    edge(R.remove, R.db, "uses"),
    edge(R.export, R.db, "uses"),
    edge(R.export, R.http, "uses"),
    edge(R.email, R.letter, "calls"),
    edge(R.email, R.http, "uses"),
    edge(R.digest, R.rank, "calls"),
    edge(R.digest, R.email, "enqueues"),
    edge(R.score, R.aiScore, "uses"),
    edge(R.rank, R.aiRank, "uses"),
    edge(R.letter, R.aiLetter, "uses"),
  ].sort((a, b) => (a.from + a.to).localeCompare(b.from + b.to));
  const count = (t: CodeNode["type"]) => nodes.filter((n) => n.type === t).length;
  return {
    app: "job-hunter",
    env,
    range: "24h",
    generated_at: now,
    state: "ok",
    map: {
      schema_version: 1,
      root: "job-hunter",
      nodes,
      edges,
      warnings: [{ file: "job_hunter/legacy/import_v1.py", message: "could not be read: syntax error on line 14" }],
      stats: {
        files_scanned: 23,
        files_skipped: 1,
        unresolved_calls: 3,
        nodes_by_type: { route: count("route"), task: count("task"), function: count("function"), llm_call: count("llm_call"), datastore: count("datastore"), external_http: count("external_http") },
        edges: edges.length,
        truncated: false,
        include_tests: false,
      },
    },
    unmapped: [{ step_id: "st_5d1c0e9a7b42", kind: "task", title: "cleanup_uploads", calls: 24, reason: "not_found" }],
  };
}

/** The answer when LLMOPS_CODE_MAP_ROOT is not set on the server (the default). */
export function offCodeMap(app: string, env: string, range: CodeMapAnswer["range"], now: number): CodeMapAnswer {
  return { app, env, range, generated_at: now, state: "off", map: null, unmapped: [] };
}
