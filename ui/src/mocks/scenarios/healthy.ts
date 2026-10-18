import { appsList, baseSummary, setup, type Scenario } from "./lib";

export function healthy(now: number): Scenario {
  const main = baseSummary(now, "job-hunter", "production", 11);
  const second = baseSummary(now, "research-agent", "production", 12);
  second.requests_total = 310;
  second.vitals.reliability = { ok_ratio: 1, previous_ok_ratio: 0.997, requests: 310 };
  return {
    kind: "data",
    data: {
      apps: appsList(now, [
        ["job-hunter", "production", 20, "ok"],
        ["research-agent", "production", 50, "ok"],
      ]),
      setup: setup(now, ["job-hunter", "research-agent"], 48210),
      summaries: { "job-hunter": main, "research-agent": second },
    },
  };
}
