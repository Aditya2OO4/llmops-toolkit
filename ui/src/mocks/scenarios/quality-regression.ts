import { appInsights, appsList, baseSummary, insight, setup, type Scenario } from "./lib";

export function qualityRegression(now: number): Scenario {
  const app = "job-hunter";
  const env = "production";
  const s = baseSummary(now, app, env, 41);
  const drop = insight(now, app, env, {
    id: "ins_quality_drop",
    rule_id: "QUAL-001",
    severity: "action",
    startedMinAgo: 180,
    title: "Answers stick to the sources less since prompt version v4: 89 to 76",
    why_it_matters: "The answers from prompt version v4 do worse on 'Sticks to the sources' than v3 did.",
    what_to_check: ["Compare v3 and v4 on Quality", "Read the test cases that got worse", "Consider switching back to v3 until it is fixed"],
    numbers: { score_a: 89, score_b: 76, cases_a: 40, cases_b: 40 },
    links: [{ kind: "quality", label: "Compare v3 and v4", query: { a: "v3", b: "v4" } }],
    how_decided:
      "The newest prompt version (v4) scores 0.13 lower than v3 on 'Sticks to the sources' (the rule flags 0.05 or more), with 40 and 40 test cases (at least 20 each).",
  });
  s.verdict = { level: "attention", top_insight_id: drop.id, silent_minutes: null };
  s.insights = [drop];
  s.vitals.quality = { score: 76, previous_score: 89, version: "v4", previous_version: "v3", kind: "test_run" };
  return {
    kind: "data",
    data: {
      apps: appsList(now, [["job-hunter", "production", 25, "attention"]]),
      setup: setup(now, [app], 49870),
      summaries: { [app]: s },
      insights: { [app]: appInsights([drop]) },
    },
  };
}
