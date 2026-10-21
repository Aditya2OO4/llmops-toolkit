import { describe, expect, it } from "vitest";
import type { Summary } from "../../api/models";
import { SCENARIOS } from "../../mocks/scenarios";
import { vitalTexts } from "./Vitals";

const NOW = 1_760_000_600;

function vitals(app = "job-hunter"): Summary["vitals"] {
  const s = SCENARIOS.healthy(NOW);
  if (s.kind !== "data") throw new Error("not a data scenario");
  return structuredClone((s.data.summaries[app] as Summary).vitals);
}

describe("vitalTexts", () => {
  it("gives each number its comparison (P5)", () => {
    const [rel, speed, spend, quality] = vitalTexts(vitals(), "24h");
    expect(rel).toMatchObject({ value: "99.2%", caption: "of requests worked", compare: ["Up 0.3% from yesterday"] });
    expect(speed).toMatchObject({ value: "0.8 s", approx: true, compare: ["Slowest 1 in 20 takes 3.1 s.", "Usual: 2.9 s."] });
    expect(spend).toMatchObject({ value: "$1.42", compare: ["About $0.0041 per request.", "Usual: $1.10 per day."] });
    expect(quality).toMatchObject({ value: "90 / 100", caption: "last test run", compare: ["Up 2 from the previous version"] });
    expect(quality?.action).toBeUndefined();
  });

  it("links answer quality to the version comparison when there are two versions", () => {
    const [, , , quality] = vitalTexts(vitals(), "24h", "/apps/job-hunter/quality");
    expect(quality?.action).toEqual({ label: "Compare versions", href: "/apps/job-hunter/quality", internal: true });
  });

  it("says when there is nothing to compare with instead of inventing a value", () => {
    const [rel, speed, spend, quality] = vitalTexts(vitals("research-agent"), "1h");
    expect(rel?.compare).toEqual(["Needs more traffic to compare with usual."]);
    expect(speed?.compare).toEqual(["Slowest 1 in 20 takes 1.2 s.", "Needs more traffic to compare with usual."]);
    expect(spend?.compare).toEqual(["About $0.00068 per request.", "Needs more traffic to compare with usual."]);
    expect(quality).toMatchObject({ value: "Not measured yet", action: { label: "Set up a quality check" } });
  });

  it("handles an app with no requests and no AI calls", () => {
    const v = vitals();
    v.reliability = { ok_ratio: null, previous_ok_ratio: null, requests: 0 };
    v.speed = { typical_ms: null, slow_ms: null, usual_typical_ms: null, usual_slow_ms: null, approx: true };
    v.ai_spend = { cost_usd: 0, per_request_usd: null, usual_cost_usd: null, calls: 0 };
    const [rel, speed, spend] = vitalTexts(v, "1h");
    expect(rel).toMatchObject({ value: "No requests yet", caption: "in the last hour" });
    expect(speed?.value).toBe("No requests yet");
    expect(spend).toMatchObject({ value: "$0", compare: ["No AI calls in the last hour."] });
  });

  it("says same, up or down for reliability and quality", () => {
    const v = vitals();
    v.reliability.previous_ok_ratio = v.reliability.ok_ratio;
    v.quality = { score: 80, previous_score: 80.2, version: "v2", previous_version: "v1", kind: "live_sample" };
    const [rel, , , quality] = vitalTexts(v, "7d");
    expect(rel?.compare).toEqual(["Same as the week before"]);
    expect(quality).toMatchObject({ caption: "live sample of real answers", compare: ["Same as the previous version"] });
  });
});
