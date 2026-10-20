import { appsList, baseSummary, setup, type Scenario } from "./lib";

export function healthy(now: number): Scenario {
  const main = baseSummary(now, "job-hunter", "production", 11);
  const second = baseSummary(now, "research-agent", "production", 12);
  second.requests_total = 310;
  // A new app: too little history for "usual" values, and no quality check yet (PRODUCT_UX 5.1 and 6.5).
  second.vitals.reliability = { ok_ratio: 1, previous_ok_ratio: null, requests: 310 };
  second.vitals.speed = { typical_ms: 450, slow_ms: 1200, usual_typical_ms: null, usual_slow_ms: null, approx: true };
  second.vitals.ai_spend = { cost_usd: 0.21, per_request_usd: 0.00068, usual_cost_usd: null, calls: 290 };
  second.vitals.quality = null;
  second.changes = [];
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
