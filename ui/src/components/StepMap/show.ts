import type { MapStep } from "../../api/models";
import { en } from "../../copy/en";
import { money } from "../../lib/format";

/** What the bars and the emphasis mean: where the time goes, where the money goes, what fails. */
export type Show = "time" | "cost" | "failures";
export const SHOWS: Show[] = ["time", "cost", "failures"];

export function weight(s: MapStep, show: Show): number {
  if (show === "cost") return s.cost_usd + s.cost_below_usd * 0.001; // ties: the caller of the costly step
  if (show === "failures") return s.failed_ratio;
  return s.time_share;
}

/** Most important first for the chosen view; steps with the same weight keep the server's order. */
export function ranked(steps: MapStep[], show: Show): MapStep[] {
  return [...steps].sort((a, b) => weight(b, show) - weight(a, show));
}

/** The one short line under a step: what the current "Show" choice says about it. */
export function caption(s: MapStep, show: Show): string {
  const t = en.map.list;
  if (show === "cost") {
    if (s.cost_usd > 0) return t.cost(money(s.cost_usd));
    return s.cost_below_usd > 0 ? t.below(money(s.cost_below_usd)) : t.ran(s.calls);
  }
  if (show === "failures") return s.failed > 0 ? t.failed(s.failed) : t.ran(s.calls);
  return t.share(Math.round(s.time_share * 100));
}
