import { ArrowUpRight, Braces, Clock, Database, Globe, Sparkles, type LucideIcon } from "lucide-react";
import type { CodeNode, CodeNodeRuntime } from "../../api/models";
import { en } from "../../copy/en";
import { duration, money } from "../../lib/format";
import styles from "./CodeMap.module.css";

export const TYPES = ["route", "task", "llm_call", "function", "datastore", "external_http"] as const;
export type PartType = (typeof TYPES)[number];

const ICONS: Record<PartType, LucideIcon> = {
  route: Globe,
  task: Clock,
  function: Braces,
  llm_call: Sparkles,
  datastore: Database,
  external_http: ArrowUpRight,
};

/** The type's icon, coloured by type; the type is also always written out, never shown by colour alone. */
export function TypeIcon({ type }: { type: string }) {
  const Icon = ICONS[type as PartType] ?? Braces;
  return <Icon aria-hidden="true" className={`${styles.icon} ${styles[`type_${type}`] ?? ""}`} strokeWidth={1.75} />;
}

export const per100 = (ratio: number) => Math.round(ratio * 100);

/** An element id for a part: part ids hold spaces and slashes ("route:app.f:POST /apply"), which break
 * aria-controls and aria-describedby lists. Every other character is spelled out, so ids stay unique. */
export const domId = (prefix: string, id: string) =>
  `${prefix}-${id.replace(/[^A-Za-z0-9_-]/g, (c) => `_${c.charCodeAt(0).toString(16)}_`)}`;

/** One line about what ran, or why the map cannot say. */
export function statusLine(r: CodeNodeRuntime | null | undefined): string {
  const t = en.codeMap.status;
  if (!r) return "";
  if (r.status === "seen") return t.ran(r.calls);
  return t[r.status];
}

export function numbers(r: CodeNodeRuntime): string[] {
  const t = en.codeMap.list;
  const out: string[] = [];
  if (r.typical_ms != null) out.push(t.typical(duration(r.typical_ms)));
  if (r.slow_ms != null) out.push(t.slow(duration(r.slow_ms)));
  if (r.failed > 0) out.push(t.failed(per100(r.failed_ratio)));
  if (r.cost_usd > 0) out.push(t.cost(money(r.cost_usd)));
  if (r.input_tokens + r.output_tokens > 0) out.push(t.words(r.input_tokens + r.output_tokens));
  return out;
}

/** Plain-words reason there are no numbers (null when it ran). */
export function why(r: CodeNodeRuntime | null | undefined, range: string): string | null {
  const w = en.codeMap.why;
  if (!r || r.status === "seen") return null;
  if (r.status === "never_seen") return w.never_seen(range);
  if (r.reason === "no_app_data") return w.no_app_data(range);
  return r.reason ? w[r.reason] : null;
}

export function matches(n: CodeNode, words: string): boolean {
  const q = words.trim().toLowerCase();
  if (!q) return true;
  return [n.label, n.file ?? "", n.function ?? "", n.path ?? "", n.provider ?? "", n.library ?? ""].some((v) => v.toLowerCase().includes(q));
}
