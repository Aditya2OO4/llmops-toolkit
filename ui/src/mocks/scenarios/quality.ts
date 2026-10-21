// Quality fixtures: per-case scores for each prompt version. The version list, every before/after
// comparison and the Overview quality vital are computed from them the way the server does
// (llmops_server/api_ui/quality.py), so the demo agrees with itself.
import type { CheckCompare, QualityCompare, QualityVersion, QualityVersions, Summary, WorseCase } from "../../api/models";
import { seeded } from "./lib";

export interface VersionSpec {
  version: string;
  kind: QualityVersion["kind"];
  runs: number;
  hoursAgo: number;
  // evaluator -> [shift added to every case, how many cases fail badly]
  checks: Record<string, [number, number]>;
}

export interface QualitySpec {
  cases: number;
  versions: VersionSpec[]; // oldest first
  content?: boolean; // content capture was on: worse cases show the question and the answer
}

export interface QualityFixture {
  versions: QualityVersions;
  compare: Record<string, QualityCompare>; // "a|b" for every ordered pair of versions
}

// Same labels as llmops_server/insights/templates.py CHECKS (the server sends them on each check).
const LABELS: Record<string, string> = {
  faithfulness: "Sticks to the sources",
  relevance: "Answers the question",
  citation_present: "Cites its sources",
  valid_json: "Returns valid data",
  recall_at_k: "Finds the right documents",
};
const SAME_WITHIN = 2;
const WORSE_CASES = 20;
const SAMPLES: [string, string][] = [
  ["Which of my skills match the Data Engineer role at Acme?", "You know Python and SQL. Acme also asks for Kubernetes, which you have used at work."],
  ["Summarise this job posting in two sentences.", "Acme is hiring a remote data engineer. The role pays well and starts next month."],
  ["Does the posting say if the job is remote?", "Yes, the job is fully remote, and the team meets in Berlin twice a year."],
  ["Write a short cover letter opening for this role.", "I have built data pipelines for five years and I would love to do the same at Acme."],
];

const q20 = (v: number) => Math.min(1, Math.max(0, Math.round(v * 20) / 20));
const points = (v: number) => Math.round(v * 1000) / 10;
const mean = (xs: number[]) => xs.reduce((s, x) => s + x, 0) / xs.length;

type Cases = Record<string, Record<string, number>>; // evaluator -> case id -> value

function caseScores(spec: QualitySpec, v: VersionSpec, base: Record<string, number[]>, seed: number): Cases {
  const out: Cases = {};
  for (const [evaluator, [shift, bad]] of Object.entries(v.checks)) {
    const rand = seeded(seed + v.version.length * 7 + evaluator.length);
    const order = Array.from({ length: spec.cases }, (_, i) => i);
    for (let i = order.length - 1; i > 0; i -= 1) {
      const j = Math.floor(rand() * (i + 1)); // Fisher-Yates: the same order on every engine
      [order[i], order[j]] = [order[j] as number, order[i] as number];
    }
    const failing = new Set(order.slice(0, bad));
    // Live samples are scored on real calls: their case ids never match a test case.
    const id = (i: number) => (v.kind === "live_sample" ? `live-${v.version}-${i}` : `q${i + 1}`);
    out[evaluator] = Object.fromEntries(
      (base[evaluator] ?? []).map((b, i) => [id(i), failing.has(i) ? 0.2 : q20(b + shift)]),
    );
  }
  return out;
}

function compare(a: QualityVersion, b: QualityVersion, ca: Cases, cb: Cases, content: boolean): QualityCompare {
  const checks: CheckCompare[] = Object.keys(ca)
    .filter((e) => e in cb)
    .sort()
    .map((evaluator) => {
      const pa = points(mean(Object.values(ca[evaluator] ?? {})));
      const pb = points(mean(Object.values(cb[evaluator] ?? {})));
      const change = Math.round((pb - pa) * 10) / 10;
      const verdict = Math.abs(change) <= SAME_WITHIN ? "same" : change > 0 ? "better" : "worse";
      return { evaluator, label: LABELS[evaluator] ?? evaluator, a: pa, b: pb, change, verdict };
    });
  const drops: [string, string, number, number][] = [];
  for (const [evaluator, cases] of Object.entries(cb)) {
    for (const [caseId, after] of Object.entries(cases)) {
      const before = ca[evaluator]?.[caseId];
      if (before !== undefined && points(before - after) > SAME_WITHIN) drops.push([caseId, evaluator, before, after]);
    }
  }
  const key = (d: (typeof drops)[number]) => `${d[0]}\u0000${d[1]}`;
  drops.sort((x, y) => x[3] - x[2] - (y[3] - y[2]) || (key(x) < key(y) ? -1 : 1));
  const worse: WorseCase[] = drops.slice(0, WORSE_CASES).map(([caseId, evaluator, before, after], i) => {
    const sample = content ? SAMPLES[i % SAMPLES.length] : undefined;
    return {
      case_id: caseId,
      evaluator,
      a: points(before),
      b: points(after),
      input: sample?.[0] ?? null,
      output: sample?.[1] ?? null,
      trace_id: null,
    };
  });
  const side = (v: QualityVersion) => ({ version: v.version, run_id: v.run_id, cases: v.cases, kind: v.kind });
  return { a: side(a), b: side(b), checks, worse_cases: worse };
}

export function qualityFixture(now: number, app: string, spec: QualitySpec, seed: number): QualityFixture {
  const rand = seeded(seed);
  const evaluators = [...new Set(spec.versions.flatMap((v) => Object.keys(v.checks)))];
  const base = Object.fromEntries(
    evaluators.map((e) => [e, Array.from({ length: spec.cases }, () => 0.75 + 0.25 * rand())]),
  );
  const scored = spec.versions.map((v) => {
    const cases = caseScores(spec, v, base, seed);
    const all = Object.values(cases).flatMap((c) => Object.values(c));
    const item: QualityVersion = {
      version: v.version,
      kind: v.kind,
      run_id: v.kind === "live_sample" ? `online-${app}-${v.version}` : `run-${app}-${v.version}`,
      runs: v.runs,
      cases: spec.cases,
      score: points(mean(all)),
      last_run_at: Math.floor(now / 60) * 60 - v.hoursAgo * 3600,
    };
    return { item, cases };
  });
  const pairs: Record<string, QualityCompare> = {};
  for (const x of scored) {
    for (const y of scored) {
      if (x !== y) pairs[`${x.item.version}|${y.item.version}`] = compare(x.item, y.item, x.cases, y.cases, Boolean(spec.content));
    }
  }
  const items = scored.map((s) => s.item).sort((x, y) => y.last_run_at - x.last_run_at);
  return { versions: { app, items }, compare: pairs };
}

/** The Overview vital reads the same numbers: newest version against the one before it. */
export function withQuality(summary: Summary, fx: QualityFixture): Summary {
  const [latest, previous] = fx.versions.items;
  summary.vitals.quality = latest
    ? {
        score: latest.score,
        previous_score: previous?.score ?? null,
        version: latest.version,
        previous_version: previous?.version ?? null,
        kind: latest.kind,
      }
    : null;
  return summary;
}

const CHECKS = ["faithfulness", "relevance", "citation_present"];
const same = (shift: number): Record<string, [number, number]> => Object.fromEntries(CHECKS.map((e) => [e, [shift, 0]]));

/** job-hunter's usual history: v2, v3, then v4 three hours ago, each a little better. */
export const JOB_HUNTER_QUALITY: QualitySpec = {
  cases: 40,
  versions: [
    { version: "v2", kind: "test_run", runs: 2, hoursAgo: 72, checks: same(-0.03) },
    { version: "v3", kind: "test_run", runs: 3, hoursAgo: 30, checks: same(0) },
    { version: "v4", kind: "test_run", runs: 1, hoursAgo: 3, checks: same(0.02) },
  ],
};
