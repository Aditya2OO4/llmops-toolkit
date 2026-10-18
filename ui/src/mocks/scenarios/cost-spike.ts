import { appsList, baseSummary, insight, setup, type Scenario } from "./lib";

export function costSpike(now: number): Scenario {
  const app = "job-hunter";
  const env = "production";
  const s = baseSummary(now, app, env, 31);
  const spend = insight(now, app, env, {
    id: "ins_cost_spike",
    rule_id: "COST-001",
    severity: "look",
    startedMinAgo: 55,
    title: "Your AI spend is 2.4 times higher than usual",
    why_it_matters: "At this rate today's AI bill will be about $3.40 instead of the usual $1.40.",
    what_to_check: [
      "See which prompt version costs the most on AI usage",
      "Check whether prompts got longer after the last change",
      "Open the most expensive requests",
    ],
    numbers: { cost_usd: 1.21, usual_cost_usd: 0.5, window_min: 60 },
    links: [{ kind: "ai", label: "Open AI usage", query: {} }],
    how_decided: "AI spend over the last 60 minutes ($1.21) is at least 2 times the usual for this hour ($0.50) and at least $0.50 more.",
  });
  s.verdict = { level: "attention", top_insight_id: spend.id, silent_minutes: null };
  s.insights = [spend];
  s.vitals.ai_spend = { cost_usd: 3.38, per_request_usd: 0.0026, usual_cost_usd: 1.4, calls: 2610 };
  return {
    kind: "data",
    data: {
      apps: appsList(now, [["job-hunter", "production", 15, "attention"]]),
      setup: setup(now, [app], 50120),
      summaries: { [app]: s },
    },
  };
}
