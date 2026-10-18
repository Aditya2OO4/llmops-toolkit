import { useSearchParams } from "react-router-dom";
import type { Range } from "../api/models";

export const RANGES: Range[] = ["1h", "24h", "7d"]; // what the switcher offers (the API also takes 6h)
const VALID = new Set<string>(["1h", "6h", "24h", "7d"]);

/** App, environment and range live in the URL so any view can be shared. */
export function useViewQuery() {
  const [params, setParams] = useSearchParams();
  const raw = params.get("range");
  const range = (raw && VALID.has(raw) ? raw : "24h") as Range;
  const env = params.get("env") ?? undefined;

  function setRange(next: Range) {
    const p = new URLSearchParams(params);
    if (next === "24h") p.delete("range");
    else p.set("range", next);
    setParams(p);
  }

  /** Query string that keeps env and range when moving between screens. */
  function keep(extra: Record<string, string | undefined> = {}): string {
    const p = new URLSearchParams();
    if (env) p.set("env", env);
    if (range !== "24h") p.set("range", range);
    for (const [k, v] of Object.entries(extra)) if (v) p.set(k, v);
    const qs = p.toString();
    return qs ? `?${qs}` : "";
  }

  return { range, env, setRange, keep };
}
