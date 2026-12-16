// Property-based tests: fast-check feeds thousands of generated numbers (tiny, huge, edge values) into the
// formatters every screen uses, and checks rules that must hold for all of them, not just the examples.
import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { duration, money, percent, pointDiff } from "./format";

const ratio = fc.double({ min: 0, max: 1, noNaN: true });
const below1 = fc.double({ min: 0, max: 1, maxExcluded: true, noNaN: true });
const ms = fc.double({ min: 0, max: 1e9, noNaN: true });
const usd = fc.double({ min: 0, max: 1e9, noNaN: true });
const value = (s: string) => Number(s.replace(/[^0-9.]/g, ""));

describe("formatters hold for any input", () => {
  it("percent never shows 100% for a ratio below 1", () => {
    fc.assert(fc.property(below1, (r) => percent(r) !== "100%"));
  });

  it("percent never goes down when the ratio goes up", () => {
    fc.assert(
      fc.property(ratio, ratio, (a, b) => {
        const [lo, hi] = a <= b ? [a, b] : [b, a];
        expect(value(percent(lo))).toBeLessThanOrEqual(value(percent(hi)));
      }),
    );
  });

  it("percent is a number from 0 to 100 with a % sign", () => {
    fc.assert(
      fc.property(ratio, (r) => {
        const s = percent(r);
        expect(s).toMatch(/^[\d,]+(\.\d)?%$/);
        expect(value(s)).toBeGreaterThanOrEqual(0);
        expect(value(s)).toBeLessThanOrEqual(100);
      }),
    );
  });

  it("pointDiff is the same both ways round and always has one decimal", () => {
    fc.assert(
      fc.property(ratio, ratio, (a, b) => {
        expect(pointDiff(a, b)).toBe(pointDiff(b, a));
        expect(pointDiff(a, b)).toMatch(/^[\d,]+\.\d%$/);
      }),
    );
  });

  it("duration is always '<n> ms' or '<n> s'", () => {
    fc.assert(
      fc.property(ms, (d) => {
        expect(duration(d)).toMatch(/^[\d,]+(\.\d)? (ms|s)$/);
      }),
    );
  });

  it("money always starts with $ and only exactly zero shows $0", () => {
    fc.assert(
      fc.property(usd, (x) => {
        const s = money(x);
        expect(s.startsWith("$")).toBe(true);
        expect(s.includes("NaN")).toBe(false);
        if (x > 0) expect(value(s)).toBeGreaterThan(0);
      }),
    );
  });
});
