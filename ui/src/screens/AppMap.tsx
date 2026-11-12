import { useEffect, useRef } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { useApps, useAppMap } from "../api/hooks";
import type { AppMap as AppMapData, MapEdge, MapStep } from "../api/models";
import { CodeSnippet } from "../components/CodeSnippet/CodeSnippet";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { EmptyState, ErrorState } from "../components/States/States";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { clockTime, duration, money } from "../lib/format";
import { STEP_SNIPPET } from "../lib/snippets";
import { useViewQuery } from "../lib/url";
import styles from "./AppMap.module.css";

type Names = ReadonlyMap<string, string>;

const per100 = (ratio: number) => Math.max(1, Math.round(ratio * 100));

/** One to three sentences: how many steps, where the time goes, what is failing (P1, answer first). */
export function answerLines(map: AppMapData, app: string): string[] {
  const t = en.map.answer;
  const lines = [t.steps(app, map.steps.length + map.hidden.steps)];
  const top = map.steps.find((s) => s.id === map.highlights.slowest);
  if (top) {
    const what = en.map.what[top.kind] ?? "";
    lines.push((top.time_share >= 0.5 ? t.most : t.top)(top.title, what));
  }
  const bad = map.steps.find((s) => s.id === map.highlights.failing);
  if (bad) lines.push(t.failing(bad.title, per100(bad.failed_ratio)));
  return lines;
}

/** "GET /apply" -> "/apply": the route the Requests screen filters by. */
function routeOf(step: MapStep): string | null {
  const m = /^[A-Z]+ (\/\S*)$/.exec(step.title);
  return step.kind === "http_server" && m ? (m[1] ?? null) : null;
}

/** "How does my app work, and where do time and money go?" - the steps of the app, most time first
 * (PRODUCT_UX 5.9, docs/APP_MAP.md section 4). */
export function AppMap() {
  const { app = "" } = useParams();
  const { env, range, keep } = useViewQuery();
  const map = useAppMap(app, env, range);
  const apps = useApps();
  if (apps.data && apps.data.items.length === 0 && !apps.isFetching) return <Navigate replace to="/setup" />;
  const t = en.map;

  return (
    <>
      <ScreenTitle question={en.questions.map} />
      <div className={styles.screen} aria-busy={map.isPending}>
        {map.isPending ? (
          <>
            <VerdictSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : map.isError ? (
          <ErrorState error={map.error} onRetry={() => void map.refetch()} />
        ) : map.data.state === "empty" || map.data.steps.length === 0 ? (
          <EmptyState body={map.data.state === "empty" ? t.empty.body : t.empty.none(en.inRange[range])} action={map.data.state === "empty" ? { label: t.empty.action, to: "/setup" } : undefined} />
        ) : (
          <Loaded map={map.data} app={app} range={en.inRange[range]} keep={keep()} />
        )}
      </div>
    </>
  );
}

function Loaded({ map, app, range, keep }: { map: AppMapData; app: string; range: string; keep: string }) {
  const t = en.map;
  const lines = answerLines(map, app);
  const onlyEndpoints = map.steps.every((s) => s.kind === "http_server");
  const oldToolkit = map.steps.some((s) => s.kind !== "db" && s.kind !== "http_client") && map.steps.every((s) => s.code === null);
  return (
    <>
      <div className={styles.answer} aria-live="polite">
        {lines.map((line, i) => (
          <p key={i} className={i === 0 ? styles.lead : styles.headline}>
            {line}
          </p>
        ))}
        {map.state === "learning" ? <p className={styles.muted}>{t.answer.learning}</p> : null}
        <p className={styles.muted}>{t.answer.basedOn(range)}</p>
      </div>
      <Steps map={map} app={app} keep={keep} />
      {map.hidden.steps > 0 ? <p className={styles.muted}>{t.hints.hidden(map.hidden.steps)}</p> : null}
      {onlyEndpoints ? (
        <section className={styles.hint}>
          <p>{t.hints.endpointsOnly}</p>
          <CodeSnippet code={STEP_SNIPPET} label={t.hints.snippetLabel} />
        </section>
      ) : null}
      {oldToolkit ? <p className={styles.muted}>{t.hints.oldToolkit}</p> : null}
    </>
  );
}

function Steps({ map, app, keep }: { map: AppMapData; app: string; keep: string }) {
  const t = en.map;
  const [params, setParams] = useSearchParams();
  const selected = params.get("step");
  const opener = useRef<string | null>(null);

  function toggle(id: string) {
    const next = new URLSearchParams(params);
    if (selected === id) next.delete("step");
    else next.set("step", id);
    opener.current = id;
    setParams(next, { replace: true });
  }

  // Escape closes the open details and puts the focus back on the step that opened them.
  useEffect(() => {
    if (!selected) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const next = new URLSearchParams(params);
      next.delete("step");
      setParams(next, { replace: true });
      document.getElementById(`step-${selected}`)?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selected, params, setParams]);

  const names = new Map(map.steps.map((s) => [s.id, s.title]));
  return (
    <section aria-labelledby="steps-title" className={styles.section}>
      <h2 id="steps-title" className={styles.title}>
        {t.list.title}
      </h2>
      <ol className={styles.list}>
        {map.steps.map((s) => {
          const open = selected === s.id;
          return (
            <li key={s.id} className={open ? `${styles.item} ${styles.open}` : styles.item}>
              <StepRow step={s} open={open} onToggle={() => toggle(s.id)} />
              {open ? <Panel step={s} map={map} names={names} app={app} keep={keep} onClose={() => toggle(s.id)} /> : null}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function StepRow({ step: s, open, onToggle }: { step: MapStep; open: boolean; onToggle: () => void }) {
  const t = en.map.list;
  const facts = [t.ran(s.calls)];
  if (s.typical_ms !== null) facts.push(t.typical(duration(s.typical_ms)));
  if (s.cost_usd > 0) facts.push(t.cost(money(s.cost_usd)));
  else if (s.cost_below_usd > 0) facts.push(t.below(money(s.cost_below_usd)));
  // Only the step's name is inside the button, so what is read out is exactly what is shown.
  // The button's ::after stretches over the whole row, so a click anywhere on the row opens it.
  return (
    <div className={styles.row}>
      <button
        type="button"
        id={`step-${s.id}`}
        className={styles.name}
        aria-expanded={open}
        aria-controls={`panel-${s.id}`}
        aria-describedby={`facts-${s.id}`}
        onClick={onToggle}
      >
        {s.title}
      </button>
      <span className={styles.share}>{t.share(Math.round(s.time_share * 100))}</span>
      <span className={styles.kind}>
        {s.kind_label}
        {s.detail ? ` · ${s.detail}` : ""}
        {s.entry ? ` · ${t.entry}` : ""}
      </span>
      <span className={styles.track} aria-hidden="true">
        <span className={styles.bar} style={{ width: `${Math.max(s.time_share * 100, 1)}%` }} />
      </span>
      <span id={`facts-${s.id}`} className={styles.facts}>
        {facts.join(" · ")}
        {s.failed > 0 ? <strong className={styles.failed}> · {t.failed(s.failed)}</strong> : null}
      </span>
    </div>
  );
}

function Panel({ step: s, map, names, app, keep, onClose }: { step: MapStep; map: AppMapData; names: Names; app: string; keep: string; onClose: () => void }) {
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
