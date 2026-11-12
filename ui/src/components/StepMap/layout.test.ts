import { describe, expect, it } from "vitest";
import { layout } from "./layout";

const ids = (n: number) => Array.from({ length: n }, (_, i) => `s${i}`);
const arrow = (from: string, to: string) => ({ from, to });

describe("picture layout", () => {
  it("puts every step in the picture exactly once, with no two boxes in the same place", () => {
    const steps = ids(12);
    const arrows = steps.slice(1).map((s, i) => arrow(steps[Math.floor(i / 2)] as string, s));
    const l = layout(steps, arrows);
    expect(l.places.map((p) => p.id).sort()).toEqual([...steps].sort());
    expect(new Set(l.places.map((p) => `${p.col}:${p.row}`)).size).toBe(steps.length);
  });

  it("starts at the left with the steps nobody called and points every arrow to the right", () => {
    const l = layout(["a", "b", "c", "d"], [arrow("a", "b"), arrow("b", "c"), arrow("a", "c"), arrow("d", "c")]);
    const col = Object.fromEntries(l.places.map((p) => [p.id, p.col]));
    expect(col).toEqual({ a: 0, d: 0, b: 1, c: 2 });
    for (const link of l.links) expect(col[link.from] as number).toBeLessThan(col[link.to] as number);
    expect(l.columns).toBe(3);
  });

  it("puts a step below the one that starts it, so lines do not cross needlessly", () => {
    const l = layout(["x", "y", "x1", "y1"], [arrow("x", "x1"), arrow("y", "y1")]);
    const row = Object.fromEntries(l.places.map((p) => [p.id, p.row]));
    expect(row["x1"]).toBeLessThan(row["y1"] as number);
    const swapped = layout(["x", "y", "y1", "x1"], [arrow("x", "x1"), arrow("y", "y1")]); // input order differs
    expect(Object.fromEntries(swapped.places.map((p) => [p.id, p.row]))["x1"]).toBe(0);
  });

  it("does not hang on a loop in the data and does not draw the arrow that closes it", () => {
    const l = layout(["a", "b", "c"], [arrow("a", "b"), arrow("b", "c"), arrow("c", "a"), arrow("b", "b")]);
    expect(l.places).toHaveLength(3);
    expect(l.links.filter((k) => k.back)).toEqual([{ from: "c", to: "a", back: true }]);
    expect(l.links.some((k) => k.from === k.to)).toBe(false);
  });

  it("handles two steps that call each other", () => {
    const l = layout(["a", "b"], [arrow("a", "b"), arrow("b", "a")]);
    expect(l.places).toHaveLength(2);
    expect(l.links.filter((k) => k.back)).toHaveLength(1);
  });

  it("gives the same places for the same input", () => {
    const steps = ids(30);
    const arrows = steps.slice(2).map((s, i) => arrow(steps[i % 7] as string, s));
    expect(layout(steps, arrows)).toEqual(layout(steps, arrows));
  });

  it("ignores arrows to steps that are not in the picture and repeated arrows", () => {
    const l = layout(["a", "b"], [arrow("a", "b"), arrow("a", "b"), arrow("a", "ghost"), arrow("ghost", "b")]);
    expect(l.links).toEqual([{ from: "a", to: "b", back: false }]);
  });

  it("puts steps with no arrows at all in the first column", () => {
    const l = layout(["a", "b", "c"], []);
    expect(l.places.every((p) => p.col === 0)).toBe(true);
    expect(l.rows).toBe(3);
  });

  it("handles 80 steps with many arrows quickly", () => {
    const steps = ids(80);
    const arrows = steps.flatMap((s, i) => [arrow(s, steps[(i * 7 + 3) % 80] as string), arrow(s, steps[(i + 1) % 80] as string)]);
    const t0 = performance.now();
    const l = layout(steps, arrows);
    expect(performance.now() - t0).toBeLessThan(500);
    expect(l.places).toHaveLength(80);
    expect(new Set(l.places.map((p) => `${p.col}:${p.row}`)).size).toBe(80);
  });

  it("answers an empty list with an empty picture", () => {
    expect(layout([], [])).toEqual({ places: [], links: [], columns: 1, rows: 0 });
  });
});
