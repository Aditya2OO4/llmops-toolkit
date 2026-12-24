import { useEffect } from "react";
import { Navigate, useParams, useSearchParams } from "react-router-dom";
import { useApps, useAppMap } from "../api/hooks";
import type { AppMap as AppMapData, MapStep } from "../api/models";
import { CodeMap } from "../components/CodeMap/CodeMap";
import { CodeSnippet } from "../components/CodeSnippet/CodeSnippet";
import { Disclosure } from "../components/Disclosure/Disclosure";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { Segmented } from "../components/Segmented/Segmented";
import { EmptyState, ErrorState } from "../components/States/States";
import { caption, ranked, SHOWS, weight, type Show } from "../components/StepMap/show";
import { StepMap } from "../components/StepMap/StepMap";
import { StepPanel, per100, type Names } from "../components/StepPanel/StepPanel";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { duration, money } from "../lib/format";
import { STEP_SNIPPET } from "../lib/snippets";
import { useViewQuery } from "../lib/url";
import { useWide } from "../lib/useWide";
import styles from "./AppMap.module.css";

const PICTURE_MAX = 40; // more steps than this and the picture would be unreadable
const PICTURE_SHOWN = 25;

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

/** "How does my app work, and where do time and money go?" - the steps of the app, as a picture or
 * a list (PRODUCT_UX 5.9, docs/APP_MAP.md section 4), or every part of its code (Part 2, "All code"). */
export function AppMap() {
  const { app = "" } = useParams();
  const { env, range, keep } = useViewQuery();
  const [params, setParams] = useSearchParams();
  const see = params.get("see") === "code" ? "code" : "ran";
  const map = useAppMap(app, env, range);
  const apps = useApps();
  if (apps.data && apps.data.items.length === 0 && !apps.isFetching) return <Navigate replace to="/setup" />;
  const t = en.map;

  function switchTo(next: "ran" | "code") {
    const p = new URLSearchParams(params);
    for (const key of ["see", "step", "part", "type", "view", "show"]) p.delete(key);
    if (next === "code") p.set("see", "code");
    setParams(p, { replace: true });
  }

  return (
    <>
      <ScreenTitle question={en.questions.map} />
      <div className={styles.screen} aria-busy={see === "ran" && map.isPending}>
        <Segmented
          name={t.see.name}
          value={see}
          options={[
            { value: "ran", label: t.see.ran },
            { value: "code", label: t.see.code },
          ]}
          onChange={switchTo}
        />
        {see === "code" ? (
          <CodeMap app={app} env={env} range={range} />
        ) : map.isPending ? (
          <>
            <VerdictSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : map.isError ? (
          <ErrorState error={map.error} onRetry={() => void map.refetch()} />
        ) : map.data.state === "empty" ? (
          <EmptyState body={t.empty.body} action={{ label: t.empty.action, to: "/setup" }} />
        ) : map.data.steps.length === 0 ? (
          <EmptyState body={t.empty.none(en.inRange[range])} />
        ) : (
          <Loaded map={map.data} app={app} range={range} keep={keep()} />
        )}
      </div>
    </>
  );
}

function Loaded({ map, app, range, keep }: { map: AppMapData; app: string; range: keyof typeof en.inRange; keep: string }) {
  const t = en.map;
  const wide = useWide();
  const [params, setParams] = useSearchParams();
  const show = (SHOWS as string[]).includes(params.get("show") ?? "") ? (params.get("show") as Show) : "time";
  const total = map.steps.length;
  const view = params.get("view") === "list" || !wide ? "list" : params.get("view") === "picture" || total <= PICTURE_MAX ? "picture" : "list";
  const selected = params.get("step");
  const names: Names = new Map(map.steps.map((s) => [s.id, s.title]));

  function set(key: string, value: string | null) {
    const next = new URLSearchParams(params);
    if (value === null) next.delete(key);
    else next.set(key, value);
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

  const toggle = (id: string) => set("step", selected === id ? null : id);
  const open = map.steps.find((s) => s.id === selected);
  const onlyEndpoints = map.steps.every((s) => s.kind === "http_server");
  const oldToolkit = map.steps.some((s) => s.kind !== "db" && s.kind !== "http_client") && map.steps.every((s) => s.code === null);
  const inPicture = total > PICTURE_MAX ? PICTURE_SHOWN : total; // too many steps: the most important ones
  const shown = ranked(map.steps, show).slice(0, view === "picture" ? inPicture : total);
  const panel = (s: MapStep) => <StepPanel step={s} map={map} names={names} app={app} keep={keep} onClose={() => toggle(s.id)} />;

  return (
    <>
      <div className={styles.answer} aria-live="polite">
        {answerLines(map, app).map((line, i) => (
          <p key={i} className={i === 0 ? styles.lead : styles.headline}>
            {line}
          </p>
        ))}
        {map.state === "learning" ? <p className={styles.muted}>{t.answer.learning}</p> : null}
        <p className={styles.muted}>{t.answer.basedOn(en.inRange[range])}</p>
      </div>
      <div className={styles.controls}>
        <Segmented
          name={t.controls.show}
          value={show}
          options={SHOWS.map((v) => ({ value: v, label: t.controls[v] }))}
          onChange={(v) => set("show", v === "time" ? null : v)}
        />
        {wide ? (
          <Segmented
            name={t.controls.view}
            value={view}
            options={[
              { value: "picture", label: t.controls.picture },
              { value: "list", label: t.controls.list },
            ]}
            onChange={(v) => set("view", v)}
          />
        ) : null}
      </div>
      {selected && !open ? <p className={styles.muted}>{t.picture.notFound(en.inRange[range])}</p> : null}
      {view === "picture" ? (
        <section aria-labelledby="picture-title" className={styles.section}>
          <h2 id="picture-title" className={styles.title}>
            {t.picture.title}
          </h2>
          {total > PICTURE_MAX ? (
            <p className={styles.muted}>
              {t.picture.tooBig(shown.length, total)}{" "}
              <button type="button" className={styles.linkButton} onClick={() => set("view", "list")}>
                {t.picture.showList}
              </button>
            </p>
          ) : null}
          <StepMap steps={shown} edges={map.edges} show={show} selected={selected} onSelect={toggle} />
          {open ? panel(open) : null}
          <Numbers steps={map.steps} />
        </section>
      ) : (
        <section aria-labelledby="steps-title" className={styles.section}>
          <h2 id="steps-title" className={styles.title}>
            {t.list.title}
          </h2>
          <ol className={styles.list}>
            {shown.map((s) => (
              <li key={s.id} className={selected === s.id ? `${styles.item} ${styles.open}` : styles.item}>
                <StepRow step={s} show={show} biggest={weight(shown[0] as MapStep, show)} open={selected === s.id} onToggle={() => toggle(s.id)} />
                {selected === s.id ? panel(s) : null}
              </li>
            ))}
          </ol>
        </section>
      )}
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

function StepRow({ step: s, show, biggest, open, onToggle }: { step: MapStep; show: Show; biggest: number; open: boolean; onToggle: () => void }) {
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
      <span className={styles.share}>{caption(s, show)}</span>
      <span className={styles.kind}>
        {s.kind_label}
        {s.detail ? ` · ${s.detail}` : ""}
        {s.entry ? ` · ${t.entry}` : ""}
      </span>
      <span className={styles.track} aria-hidden="true">
        <span className={styles.bar} style={{ width: `${biggest > 0 ? Math.max((weight(s, show) / biggest) * 100, 1) : 0}%` }} />
      </span>
      <span id={`facts-${s.id}`} className={styles.facts}>
        {facts.join(" · ")}
        {s.failed > 0 ? <strong className={styles.failed}> · {t.failed(s.failed)}</strong> : null}
      </span>
    </div>
  );
}

/** The same numbers as plain text, behind a fold: nothing in the picture is conveyed by shape alone. */
function Numbers({ steps }: { steps: MapStep[] }) {
  const c = en.map.picture.columns;
  return (
    <Disclosure summary={en.map.picture.numbers}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">{c.step}</th>
            <th scope="col">{c.share}</th>
            <th scope="col">{c.ran}</th>
            <th scope="col">{c.failed}</th>
            <th scope="col">{c.typical}</th>
            <th scope="col">{c.cost}</th>
          </tr>
        </thead>
        <tbody>
          {steps.map((s) => (
            <tr key={s.id}>
              <th scope="row">{s.title}</th>
              <td>{Math.round(s.time_share * 100)}%</td>
              <td>{s.calls.toLocaleString("en-US")}</td>
              <td>{s.failed.toLocaleString("en-US")}</td>
              <td>{s.typical_ms === null ? "" : duration(s.typical_ms)}</td>
              <td>{money(s.cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Disclosure>
  );
}
