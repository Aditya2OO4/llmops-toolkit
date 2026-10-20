import { describe, expect, it } from "vitest";
import { duration, money, percent, pointDiff } from "./format";

describe("number formats", () => {
  it("percent never claims 100% when something failed", () => {
    expect(percent(0.992)).toBe("99.2%");
    expect(percent(1)).toBe("100%");
    expect(percent(0.9996)).toBe("99.9%");
  });

  it("point difference", () => {
    expect(pointDiff(0.992, 0.989)).toBe("0.3%");
    expect(pointDiff(0.951, 0.993)).toBe("4.2%");
  });

  it("durations in seconds, very fast ones in ms", () => {
    expect(duration(12.4)).toBe("12 ms");
    expect(duration(800)).toBe("0.8 s");
    expect(duration(140)).toBe("0.1 s");
    expect(duration(3100)).toBe("3.1 s");
    expect(duration(61000)).toBe("61 s");
  });

  it("money keeps small amounts readable", () => {
    expect(money(1.42)).toBe("$1.42");
    expect(money(0.0041)).toBe("$0.0041");
    expect(money(0)).toBe("$0");
    expect(money(1234.5)).toBe("$1,234.50");
  });
});
