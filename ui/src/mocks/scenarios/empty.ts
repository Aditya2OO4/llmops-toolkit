import { advancedInfo, setup, type Scenario } from "./lib";

// Fresh install: nothing has ever arrived. "/" sends the person to Setup.
export function empty(now: number): Scenario {
  return {
    kind: "data",
    data: { apps: { items: [], next_cursor: null }, setup: setup(now, [], 0), summaries: {}, insights: {}, requests: {}, stories: {}, ai: {}, quality: {}, advanced: advancedInfo("core"), maps: {} },
  };
}
