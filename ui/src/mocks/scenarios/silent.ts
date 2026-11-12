import { aiFixture, JOB_HUNTER } from "./ai";
import { JOB_HUNTER_QUALITY, qualityFixture, withQuality } from "./quality";
import { advancedInfo, appInsights, appsList, baseSummary, insight, minuteOf, pulse, setup, type Scenario } from "./lib";
import { jobHunterMap } from "./maps";
import { KINDS, traffic } from "./requests";

export function silent(now: number): Scenario {
  const app = "job-hunter";
  const env = "production";
  const quietMin = 47;
  const s = baseSummary(now, app, env, 51);
  const quality = qualityFixture(now, app, JOB_HUNTER_QUALITY, 51);
  withQuality(s, quality);
  const quiet = insight(now, app, env, {
    id: "ins_silent",
    rule_id: "SILENT-001",
    severity: "action",
    startedMinAgo: quietMin - 10, // flagged after 10 quiet minutes
    title: `${app} has sent nothing for ${quietMin} minutes`,
    why_it_matters: "It may be down, or the toolkit may have stopped sending data.",
    what_to_check: [
      "Check that your app is running",
      "Run llmops doctor in your project folder",
      "Look at your app's own output for messages from the toolkit",
    ],
    numbers: { quiet_min: quietMin },
    links: [{ kind: "requests", label: "See the last requests", query: { tab: "recent" } }],
    how_decided: `No data has arrived from ${app} for ${quietMin} minutes (the rule flags 10 minutes or more), and it sent data in the 24 hours before.`,
  });
  s.verdict = { level: "silent", top_insight_id: quiet.id, silent_minutes: quietMin };
  s.insights = [quiet];
  s.pulse = pulse(now, { seed: 51, perMinute: 12, silent: (i) => i >= 60 - quietMin });
  s.requests_total = 860;
  s.vitals.reliability = { ok_ratio: 0.994, previous_ok_ratio: 0.992, requests: 860 };
  const t = traffic(now, app, env, 51, [
    { kind: KINDS.apply, count: 5, minutesAgo: [48, 60] },
    { kind: KINDS.jobs, count: 5, minutesAgo: [48, 60] },
  ]);
  return {
    kind: "data",
    data: {
      apps: appsList(now, [["job-hunter", "production", now - (minuteOf(now) - quietMin * 60), "silent"]]),
      setup: setup(now, [app], 47100),
      summaries: { [app]: s },
      insights: { [app]: appInsights([quiet]) },
      requests: { [app]: t.rows },
      stories: t.stories,
      advanced: advancedInfo("core"),
      ai: { [app]: aiFixture(now, s, 51, JOB_HUNTER, t) },
      quality: { [app]: quality },
      maps: { [app]: jobHunterMap(now, env, s.requests_total, "quiet", quietMin * 60) },
    },
  };
}
