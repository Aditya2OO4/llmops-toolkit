import { aiFixture, JOB_HUNTER } from "./ai";
import { JOB_HUNTER_QUALITY, qualityFixture, withQuality } from "./quality";
import { advancedInfo, appInsights, appsList, baseSummary, insight, pulse, setup, type Scenario } from "./lib";
import { jobHunterMap } from "./maps";
import { KINDS, traffic } from "./requests";

// Error spike on one route plus a slow route: "critical" (>= 10% failing uses critical wording).
// Words are exactly what the insights engine writes for this data (tests/test_insights_api.py).
export function degraded(now: number): Scenario {
  const app = "job-hunter";
  const env = "production";
  const s = baseSummary(now, app, env, 21);
  const quality = qualityFixture(now, app, JOB_HUNTER_QUALITY, 21);
  withQuality(s, quality);
  const failing = insight(now, app, env, {
    id: "ins_degraded_err",
    rule_id: "ERR-001",
    severity: "action",
    startedMinAgo: 14,
    title: "12 of every 100 requests to /apply are failing",
    why_it_matters: "People using /apply are seeing errors right now.",
    what_to_check: [
      "Open a failed request and read its story",
      "Look at the newest error message in the logs",
      "Check whether it started after a deploy or prompt change",
    ],
    numbers: { failed_share: 0.12, usual_share: 0, window_min: 15, requests: 50 },
    links: [{ kind: "requests", label: "See failed requests", query: { tab: "failed", route: "/apply" } }],
    how_decided:
      "Failed requests to /apply over the last 15 minutes (12.0%) are at least 2.0% and at least 3 times the usual (0.0%), with 50 requests. Usual is the previous 24 hours.",
  });
  const slow = insight(now, app, env, {
    id: "ins_degraded_slow",
    rule_id: "SLOW-001",
    severity: "look",
    startedMinAgo: 32,
    title: "The slowest requests to /search now take about 9.8 s, usually 2.4 s",
    why_it_matters: "Some people wait much longer than usual on /search.",
    what_to_check: ["Open one of the slowest requests and see which step takes longest", "Check the AI model's speed on AI usage"],
    numbers: { slow_ms: 9750, usual_slow_ms: 2425, window_min: 15, requests: 40 },
    links: [{ kind: "requests", label: "See the slowest requests", query: { tab: "slowest", route: "/search" } }],
    how_decided:
      "The slowest 1 in 20 requests to /search over 15 minutes took about 9.8 s, at least 2 times the usual 2.4 s and at least 1.0 s, with 40 requests. Usual is the previous 24 hours. Times are approximate.",
  });
  const jobs = insight(now, app, env, {
    id: "ins_degraded_jobs",
    rule_id: "TASK-001",
    severity: "look",
    startedMinAgo: 190,
    resolvedMinAgo: 125,
    title: "6 of every 100 background jobs are failing",
    why_it_matters: "Work your app hands to the background is not getting done.",
    what_to_check: [
      "Look at the newest error message in the logs",
      "Check that the worker is running and can reach its database and queue",
      "Check whether it started after a deploy or prompt change",
    ],
    numbers: { failed_share: 0.06, jobs: 50, window_min: 15 },
    links: [{ kind: "logs", label: "See failed requests", query: { tab: "failed" } }],
    how_decided:
      "3 of 50 background jobs over the last 15 minutes failed (6.0%); the rule flags at least 5.0% with at least 10 jobs.",
  });
  s.verdict = { level: "critical", top_insight_id: failing.id, silent_minutes: null };
  s.insights = [failing, slow];
  s.pulse = pulse(now, { seed: 21, perMinute: 15, failing: (i) => i >= 46, slow: (i) => i >= 28 && i < 46 && i % 3 === 0 });
  s.vitals.reliability = { ok_ratio: 0.951, previous_ok_ratio: 0.993, requests: 1310 };
  s.vitals.speed = { typical_ms: 1100, slow_ms: 6200, usual_typical_ms: 700, usual_slow_ms: 2900, approx: true };
  s.requests_total = 1310;
  const t = traffic(now, app, env, 21, [
    { kind: KINDS.applyFails, count: 6, minutesAgo: [1, 14] },
    { kind: KINDS.apply, count: 4, minutesAgo: [2, 60] },
    { kind: KINDS.searchSlow, count: 5, minutesAgo: [1, 30] },
    { kind: KINDS.jobs, count: 5, minutesAgo: [1, 120] },
  ]);
  return {
    kind: "data",
    data: {
      apps: appsList(now, [["job-hunter", "production", 10, "critical"]]),
      setup: setup(now, [app], 51330),
      summaries: { [app]: s },
      insights: { [app]: appInsights([failing, slow], [jobs]) },
      requests: { [app]: t.rows },
      stories: t.stories,
      advanced: advancedInfo("advanced", true),
      ai: { [app]: aiFixture(now, s, 21, JOB_HUNTER, t) },
      quality: { [app]: quality },
      maps: { [app]: jobHunterMap(now, env, s.requests_total, "degraded", 60, t.rows.find((r) => r.outcome === "failed")?.trace_id) },
    },
  };
}
