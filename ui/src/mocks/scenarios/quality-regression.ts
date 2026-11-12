import { aiFixture, JOB_HUNTER } from "./ai";
import { advancedInfo, appInsights, appsList, baseSummary, insight, setup, type Scenario } from "./lib";
import { qualityFixture, withQuality } from "./quality";
import { jobHunterMap } from "./maps";
import { KINDS, traffic } from "./requests";

export function qualityRegression(now: number): Scenario {
  const app = "job-hunter";
  const env = "production";
  const s = baseSummary(now, app, env, 41);
  // v4 makes several answers drift from the sources; content capture is on, so the cases show text.
  const quality = qualityFixture(
    now,
    app,
    {
      cases: 40,
      content: true,
      versions: [
        { version: "v3", kind: "test_run", runs: 3, hoursAgo: 30, checks: { faithfulness: [0, 0], relevance: [0, 0], citation_present: [0, 0] } },
        { version: "v4", kind: "test_run", runs: 1, hoursAgo: 3, checks: { faithfulness: [0, 7], relevance: [0.01, 0], citation_present: [0, 0] } },
      ],
    },
    41,
  );
  withQuality(s, quality);
  // The finding uses the same numbers the Quality screen shows (like QUAL-001 on the server).
  const check = quality.compare["v3|v4"]?.checks.find((c) => c.evaluator === "faithfulness");
  const [a, b] = [check?.a ?? 0, check?.b ?? 0];
  const drop = insight(now, app, env, {
    id: "ins_quality_drop",
    rule_id: "QUAL-001",
    severity: "action",
    startedMinAgo: 180,
    title: `Answers stick to the sources less since prompt version v4: ${Math.round(a)} to ${Math.round(b)}`,
    why_it_matters: "The answers from prompt version v4 do worse on 'Sticks to the sources' than v3 did.",
    what_to_check: ["Compare v3 and v4 on Quality", "Read the test cases that got worse", "Consider switching back to v3 until it is fixed"],
    numbers: { score_a: a, score_b: b, cases_a: 40, cases_b: 40 },
    links: [{ kind: "quality", label: "Compare v3 and v4", query: { a: "v3", b: "v4" } }],
    how_decided: `The newest prompt version (v4) scores ${((a - b) / 100).toFixed(2)} lower than v3 on 'Sticks to the sources' (the rule flags 0.05 or more), with 40 and 40 test cases (at least 20 each).`,
  });
  s.verdict = { level: "attention", top_insight_id: drop.id, silent_minutes: null };
  s.insights = [drop];
  const t = traffic(now, app, env, 41, [
    { kind: KINDS.apply, count: 8, minutesAgo: [1, 180] },
    { kind: KINDS.search, count: 6, minutesAgo: [2, 120] },
    { kind: KINDS.jobs, count: 4, minutesAgo: [1, 90] },
  ]);
  return {
    kind: "data",
    data: {
      apps: appsList(now, [["job-hunter", "production", 25, "attention"]]),
      setup: setup(now, [app], 49870),
      summaries: { [app]: s },
      insights: { [app]: appInsights([drop]) },
      requests: { [app]: t.rows },
      stories: t.stories,
      advanced: advancedInfo("core"),
      ai: { [app]: aiFixture(now, s, 41, JOB_HUNTER, t) },
      quality: { [app]: quality },
      maps: { [app]: jobHunterMap(now, env, s.requests_total, "ok") },
    },
  };
}
