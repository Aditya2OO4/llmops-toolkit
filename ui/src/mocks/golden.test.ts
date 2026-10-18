// @vitest-environment node
// The scenario fixtures are the golden API examples: this test writes/compares
// docs/ui-api-examples/<scenario>.json, and the server test validates the same files against
// its Pydantic models, so the mock UI can never drift from the real API.
// Regenerate after changing a scenario: npm run gen:examples
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { SCENARIO_NAMES, SCENARIOS } from "./scenarios";

const DIR = resolve(__dirname, "../../../docs/ui-api-examples");
const FIXED_NOW = 1_760_000_600;

describe("golden API examples", () => {
  for (const name of SCENARIO_NAMES) {
    it(`${name} matches docs/ui-api-examples/${name}.json`, () => {
      const scenario = SCENARIOS[name](FIXED_NOW);
      const body = scenario.kind === "error" ? scenario.error : scenario.data;
      const text = `${JSON.stringify(body, null, 2)}\n`;
      const path = resolve(DIR, `${name}.json`);
      if (process.env.UPDATE_GOLDEN === "1") {
        mkdirSync(DIR, { recursive: true });
        writeFileSync(path, text);
      }
      expect(existsSync(path), "run: npm run gen:examples").toBe(true);
      expect(readFileSync(path, "utf8").replace(/\r\n/g, "\n")).toBe(text);
    });
  }
});
