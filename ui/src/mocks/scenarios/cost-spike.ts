import { aiFixture, JOB_HUNTER } from "./ai";
import { JOB_HUNTER_QUALITY, qualityFixture, withQuality } from "./quality";
import { advancedInfo, appInsights, appsList, baseSummary, insight, setup, type Scenario } from "./lib";
import { jobHunterMap } from "./maps";
import { KINDS, traffic } from "./requests";

export function costSpike(now: number): Scenario {
  const app = "job-hunter";
  const env = "production";
  const s = baseSummary(now, app, env, 31);
  // v4 has no test run yet, only live samples of real answers ("Live sample" on Quality).
  const versions = JOB_HUNTER_QUALITY.versions.map((v) => (v.version === "v4" ? { ...v, kind: "live_sample" as const, runs: 2 } : v));
  const quality = qualityFixture(now, app, { ...JOB_HUNTER_QUALITY, versions }, 31);
  withQuality(s, quality);
  const spend = insight(now, app, env, {
    id: "ins_cost_spike",
    rule_id: "COST-001",
    severity: "look",
    startedMinAgo: 55,
    title: "Your AI spend is 2.4 times higher than usual",
    why_it_matters: "At this rate the next 24 hours will cost about $29.04 instead of the usual $12.00.",
    what_to_check: [
      "See which prompt version costs the most on AI usage",
      "Check whether prompts got longer after the last change",
      "Open the most expensive requests",
    ],
    numbers: { cost_usd: 1.21, usual_cost_usd: 0.5, window_min: 60 },
    links: [{ kind: "ai", label: "Open AI usage", query: {} }],
    how_decided:
      "AI spend over the last 60 minutes ($1.21) is at least 2 times the usual for this hour ($0.50) and at least $0.50 more. Usual is the previous 24 hours.",
  });
  // Snoozed earlier today: listed last on Needs attention, never on Overview.
  const longer = insight(now, app, env, {
    id: "ins_cost_longer",
    rule_id: "COST-002",
    severity: "fyi",
    startedMinAgo: 240,
    snoozedForMin: 20 * 60,
    title: "Prompts got 40% longer: the AI now reads about 1,190 tokens per call, up from 850",
    why_it_matters: "Tokens are the words the AI reads and writes. You pay for each one, and longer prompts are slower.",
    what_to_check: ["Check what changed in the prompt or in the documents you send with it", "Compare prompt versions on AI usage"],
    numbers: { input_tokens: 1190, usual_input_tokens: 850 },
    links: [{ kind: "ai", label: "Open AI usage", query: {} }],
    how_decided:
      "The average words the AI read per call (tokens) over the last 60 minutes (1,190, 212 calls) is at least 1.3 times the previous 24 hours (850, 2,398 calls).",
  });
  s.verdict = { level: "attention", top_insight_id: spend.id, silent_minutes: null };
  s.insights = [spend];
  s.vitals.ai_spend = { cost_usd: 3.38, per_request_usd: 0.0026, usual_cost_usd: 1.4, calls: 2610 };
  const t = traffic(now, app, env, 31, [
    { kind: { ...KINDS.apply, ai: { ...KINDS.apply.ai, input: 2240, cost: 0.0011 } }, count: 8, minutesAgo: [1, 60] },
    { kind: KINDS.search, count: 6, minutesAgo: [2, 120] },
    { kind: KINDS.jobs, count: 4, minutesAgo: [1, 90] },
  ]);
  return {
    kind: "data",
    data: {
      apps: appsList(now, [["job-hunter", "production", 15, "attention"]]),
      setup: setup(now, [app], 50120),
      summaries: { [app]: s },
      insights: { [app]: appInsights([spend, longer]) },
      requests: { [app]: t.rows },
      stories: t.stories,
      advanced: advancedInfo("core"),
      ai: { [app]: aiFixture(now, s, 31, { ...JOB_HUNTER, spikeLastHourUsd: 1.21 }, t) },
      quality: { [app]: quality },
      maps: { [app]: jobHunterMap(now, env, s.requests_total, "costly") },
    },
  };
}
