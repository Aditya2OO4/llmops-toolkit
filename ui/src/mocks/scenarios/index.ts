import { costSpike } from "./cost-spike";
import { degraded } from "./degraded";
import { empty } from "./empty";
import { error } from "./error";
import { healthy } from "./healthy";
import type { Scenario, ScenarioName } from "./lib";
import { qualityRegression } from "./quality-regression";
import { silent } from "./silent";
import { unusualVisitors } from "./unusual-visitors";

export type { Scenario, ScenarioName } from "./lib";

export const SCENARIOS: Record<ScenarioName, (now: number) => Scenario> = {
  healthy,
  degraded,
  "cost-spike": costSpike,
  "quality-regression": qualityRegression,
  silent,
  "unusual-visitors": unusualVisitors,
  empty,
  error,
};

export const SCENARIO_NAMES = Object.keys(SCENARIOS) as ScenarioName[];

export function isScenario(name: string | null): name is ScenarioName {
  return name !== null && name in SCENARIOS;
}
