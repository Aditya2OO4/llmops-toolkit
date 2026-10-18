import { appsList, baseSummary, insight, pulse, setup, type Scenario } from "./lib";

// Error spike on one route plus a slow route: "critical" (>= 10% failing uses critical wording).
export function degraded(now: number): Scenario {
  const app = "job-hunter";
  const env = "production";
  const s = baseSummary(now, app, env, 21);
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
    numbers: { failed_share: 0.12, usual_share: 0.004, window_min: 15, requests: 212 },
    links: [{ kind: "requests", label: "See failed requests", query: { tab: "failed", route: "/apply" } }],
    how_decided:
      "Failed requests over the last 15 minutes (12.0%) are at least 2% and at least 3 times the usual (0.4%), with 212 requests.",
  });
  const slow = insight(now, app, env, {
    id: "ins_degraded_slow",
    rule_id: "SLOW-001",
    severity: "look",
    startedMinAgo: 32,
    title: "The slowest requests to /search now take about 6.2 s, usually 2.1 s",
    why_it_matters: "Some people wait much longer than usual for search results.",
    what_to_check: ["Open one of the slowest requests and see which step takes longest", "Check the AI model's speed on AI usage"],
    numbers: { slow_ms: 6200, usual_slow_ms: 2100, window_min: 15, requests: 96 },
    links: [{ kind: "requests", label: "See the slowest requests", query: { tab: "slowest", route: "/search" } }],
    how_decided:
      "The slowest 1 in 20 requests to /search over 15 minutes took about 6.2 s, at least 2 times the usual 2.1 s, with 96 requests.",
  });
  s.verdict = { level: "critical", top_insight_id: failing.id, silent_minutes: null };
  s.insights = [failing, slow];
  s.pulse = pulse(now, { seed: 21, perMinute: 15, failing: (i) => i >= 46, slow: (i) => i >= 28 && i < 46 && i % 3 === 0 });
  s.vitals.reliability = { ok_ratio: 0.951, previous_ok_ratio: 0.993, requests: 1310 };
  s.vitals.speed = { typical_ms: 1100, slow_ms: 6200, usual_typical_ms: 700, usual_slow_ms: 2900, approx: true };
  s.requests_total = 1310;
  return {
    kind: "data",
    data: {
      apps: appsList(now, [["job-hunter", "production", 10, "critical"]]),
      setup: setup(now, [app], 51330),
      summaries: { [app]: s },
    },
  };
}
