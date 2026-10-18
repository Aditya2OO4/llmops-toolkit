// Mock API for the demo build and for screenshots: serves the scenario fixtures, never the network.
import { isScenario, SCENARIOS, type ScenarioName } from "../mocks/scenarios";
import { pulse } from "../mocks/scenarios/lib";
import { ApiError, type Api, type Summary } from "./models";

const KEY = "llmops.scenario";

export function currentScenario(): ScenarioName {
  const fromUrl = new URLSearchParams(window.location.search).get("scenario");
  if (isScenario(fromUrl)) {
    try {
      sessionStorage.setItem(KEY, fromUrl);
    } catch {
      // storage can be blocked; the URL still works
    }
    return fromUrl;
  }
  try {
    const stored = sessionStorage.getItem(KEY);
    if (isScenario(stored)) return stored;
  } catch {
    // ignore
  }
  return "healthy";
}

function data() {
  const scenario = SCENARIOS[currentScenario()](Date.now() / 1000);
  if (scenario.kind === "error") throw new ApiError("network", scenario.error.error.message);
  return scenario.data;
}

function noData(app: string, range: Summary["range"]): Summary {
  const now = Date.now() / 1000;
  return {
    app,
    env: "local",
    range,
    generated_at: now,
    verdict: { level: "no_data", top_insight_id: null, silent_minutes: null },
    requests_total: 0,
    pulse: pulse(now, { seed: 1, perMinute: 0, silent: () => true }),
    vitals: {
      reliability: { ok_ratio: null, previous_ok_ratio: null, requests: 0 },
      speed: { typical_ms: null, slow_ms: null, usual_typical_ms: null, usual_slow_ms: null, approx: true },
      ai_spend: { cost_usd: 0, per_request_usd: null, usual_cost_usd: null, calls: 0 },
      quality: null,
    },
    insights: [],
    changes: [],
  };
}

export const mockApi: Api = {
  apps: async () => data().apps,
  setupStatus: async () => data().setup,
  summary: async (app, { range }) => {
    const found = data().summaries[app];
    return found ? { ...found, range } : noData(app, range);
  },
};
