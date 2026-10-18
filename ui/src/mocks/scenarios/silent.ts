import { appsList, baseSummary, minuteOf, pulse, setup, type Scenario } from "./lib";

export function silent(now: number): Scenario {
  const app = "job-hunter";
  const env = "production";
  const quietMin = 47;
  const s = baseSummary(now, app, env, 51);
  s.verdict = { level: "silent", top_insight_id: null, silent_minutes: quietMin };
  s.pulse = pulse(now, { seed: 51, perMinute: 12, silent: (i) => i >= 60 - quietMin });
  s.requests_total = 860;
  s.vitals.reliability = { ok_ratio: 0.994, previous_ok_ratio: 0.992, requests: 860 };
  return {
    kind: "data",
    data: {
      apps: appsList(now, [["job-hunter", "production", now - (minuteOf(now) - quietMin * 60), "silent"]]),
      setup: setup(now, [app], 47100),
      summaries: { [app]: s },
    },
  };
}
