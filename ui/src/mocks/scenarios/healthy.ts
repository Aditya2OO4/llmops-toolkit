import { aiFixture, JOB_HUNTER } from "./ai";
import { JOB_HUNTER_QUALITY, qualityFixture, withQuality } from "./quality";
import { advancedInfo, appInsights, appsList, baseSummary, insight, setup, type Scenario } from "./lib";
import { jobHunterCodeMap } from "./codeMaps";
import { jobHunterMap, researchAgentMap } from "./maps";
import { KINDS, KNOWN_TRACE, story, traffic } from "./requests";

export function healthy(now: number): Scenario {
  const main = baseSummary(now, "job-hunter", "production", 11);
  const quality = qualityFixture(now, "job-hunter", JOB_HUNTER_QUALITY, 11);
  withQuality(main, quality);
  const second = baseSummary(now, "research-agent", "production", 12);
  second.requests_total = 310;
  // A new app: too little history for "usual" values, and no quality check yet (PRODUCT_UX 5.1 and 6.5).
  second.vitals.reliability = { ok_ratio: 1, previous_ok_ratio: null, requests: 310 };
  second.vitals.speed = { typical_ms: 450, slow_ms: 1200, usual_typical_ms: null, usual_slow_ms: null, approx: true };
  second.vitals.ai_spend = { cost_usd: 0.21, per_request_usd: 0.00068, usual_cost_usd: null, calls: 290 };
  second.vitals.quality = null;
  second.changes = [];
  // Fixed yesterday: nothing open, one item in the Resolved tab.
  const fixed = insight(now, "job-hunter", "production", {
    id: "ins_healthy_fixed",
    rule_id: "ERR-001",
    severity: "look",
    startedMinAgo: 26 * 60,
    resolvedMinAgo: 25 * 60,
    title: "3 of every 100 requests to /apply are failing",
    why_it_matters: "Some people using /apply are seeing errors.",
    what_to_check: [
      "Open a failed request and read its story",
      "Look at the newest error message in the logs",
      "Check whether it started after a deploy or prompt change",
    ],
    numbers: { failed_share: 0.031, usual_share: 0.004, window_min: 15, requests: 196 },
    links: [{ kind: "requests", label: "See failed requests", query: { tab: "failed", route: "/apply" } }],
    how_decided:
      "Failed requests to /apply over the last 15 minutes (3.1%) are at least 2.0% and at least 3 times the usual (0.4%), with 196 requests. Usual is the same hour on the previous 7 days.",
  });
  const known = story(KNOWN_TRACE, Math.floor(now - 120), "job-hunter", "production", KINDS.apply);
  const jobs = traffic(now, "job-hunter", "production", 11, [
    { kind: KINDS.apply, count: 6, minutesAgo: [5, 180] },
    { kind: KINDS.search, count: 6, minutesAgo: [3, 200] },
    { kind: KINDS.jobs, count: 8, minutesAgo: [1, 240] },
  ], [known]);
  const research = traffic(now, "research-agent", "production", 12, [{ kind: KINDS.ask, count: 6, minutesAgo: [2, 300] }]);
  return {
    kind: "data",
    data: {
      apps: appsList(now, [
        ["job-hunter", "production", 20, "ok"],
        ["research-agent", "production", 50, "ok"],
      ]),
      setup: setup(now, ["job-hunter", "research-agent"], 48210),
      summaries: { "job-hunter": main, "research-agent": second },
      insights: { "job-hunter": appInsights([], [fixed]), "research-agent": appInsights([]) },
      requests: { "job-hunter": jobs.rows, "research-agent": research.rows },
      stories: { ...jobs.stories, ...research.stories },
      advanced: advancedInfo("advanced"),
      quality: { "job-hunter": quality },
      maps: {
        "job-hunter": jobHunterMap(now, "production", main.requests_total, "ok"),
        "research-agent": researchAgentMap(now, "production", second.requests_total),
      },
      code_maps: { "job-hunter": jobHunterCodeMap(now, "production", jobHunterMap(now, "production", main.requests_total, "ok")) },
      ai: {
        "job-hunter": aiFixture(now, main, 11, JOB_HUNTER, jobs),
        "research-agent": aiFixture(
          now,
          second,
          12,
          { models: [["groq", "llama-3.3-70b", 1, 1, 1100, 0]], versions: [["", 1, 1, 1100, 0]] },
          research,
        ),
      },
    },
  };
}
