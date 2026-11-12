import { Link } from "react-router-dom";
import type { AppMap as AppMapData, MapEdge, MapStep } from "../../api/models";
import { en } from "../../copy/en";
import { clockTime, duration } from "../../lib/format";
import styles from "./StepPanel.module.css";

export type Names = ReadonlyMap<string, string>;

export const per100 = (ratio: number) => Math.max(1, Math.round(ratio * 100));

/** "GET /apply" -> "/apply": the route the Requests screen filters by. */
function routeOf(step: MapStep): string | null {
  const m = /^[A-Z]+ (\/\S*)$/.exec(step.title);
  return step.kind === "http_server" && m ? (m[1] ?? null) : null;
}

/** The details of one step: where it lives, what calls it, how it compares with before, its links. */
export function StepPanel({ step: s, map, names, app, keep, onClose }: { step: MapStep; map: AppMapData; names: Names; app: string; keep: string; onClose: () => void }) {
  const t = en.map.panel;
  const callers = map.edges.filter((e) => e.to === s.id);
  const calls = map.edges.filter((e) => e.from === s.id);
  const route = routeOf(s);
  const failedLink = route && s.failed > 0 ? `/apps/${encodeURIComponent(app)}/requests?${new URLSearchParams({ tab: "failed", route }).toString()}` : null;
  const traceId = s.last_failure?.trace_id;
  const inside = s.kind === "db" || s.kind === "http_client";
  return (
    <div id={`panel-${s.id}`} role="region" aria-label={s.title} className={styles.panel}>
      <section aria-labelledby={`where-${s.id}`}>
        <h3 id={`where-${s.id}`} className={styles.sub}>
          {t.where}
        </h3>
        {s.code ? (
          <>
            <p className={styles.mono}>{t.code(s.code.function, s.code.file, s.code.line)}</p>
            <p className={styles.muted}>{t.seen(clockTime(s.code.seen_at))}</p>
          </>
        ) : (
          <p className={styles.muted}>{inside ? t.noCodeInside : t.noCode}</p>
        )}
      </section>
      <Neighbours title={t.callers} edges={callers} pick={(e) => e.from} names={names} />
      <Neighbours title={t.calls} edges={calls} pick={(e) => e.to} names={names} />
      <Before step={s} />
      {s.last_failure ? <p>{t.lastFailure(clockTime(s.last_failure.ts), s.last_failure.error_type)}</p> : null}
      <div className={styles.links}>
        {traceId ? (
          <Link className={styles.link} to={`/requests/${traceId}${keep}`}>
            {t.openRequest}
          </Link>
        ) : null}
        {failedLink ? (
          <Link className={styles.link} to={failedLink}>
            {t.seeFailed}
          </Link>
        ) : null}
        <button type="button" className={styles.link} onClick={onClose}>
          {t.close}
        </button>
      </div>
    </div>
  );
}

function Neighbours({ title, edges, pick, names }: { title: string; edges: MapEdge[]; pick: (e: MapEdge) => string; names: Names }) {
  const t = en.map.panel;
  if (edges.length === 0) return null;
  return (
    <section>
      <h3 className={styles.sub}>{title}</h3>
      <ul className={styles.plain}>
        {edges.map((e) => (
          <li key={`${e.from}-${e.to}`}>
            {names.get(pick(e)) ?? pick(e)} <span className={styles.muted}>({t.times(e.calls)})</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Before({ step: s }: { step: MapStep }) {
  const t = en.map.panel;
  if (s.previous_calls === null) return <p className={styles.muted}>{t.needsMore}</p>;
  const bits = [t.beforeRan(s.previous_calls)];
  if (s.previous_failed_ratio !== null && s.previous_failed_ratio > 0) bits.push(t.beforeFailed(per100(s.previous_failed_ratio)));
  if (s.previous_typical_ms !== null) bits.push(t.beforeTypical(duration(s.previous_typical_ms)));
  return (
    <p>
      <span className={styles.sub}>{t.before}: </span>
      {bits.join(" · ")}
    </p>
  );
}
