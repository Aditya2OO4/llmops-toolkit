import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useCodeMap } from "../../api/hooks";
import type { CodeGraph, CodeMapAnswer, CodeNode, Range } from "../../api/models";
import { en } from "../../copy/en";
import { useWide } from "../../lib/useWide";
import { CodeSnippet } from "../CodeSnippet/CodeSnippet";
import { Disclosure } from "../Disclosure/Disclosure";
import { Segmented } from "../Segmented/Segmented";
import { EmptyState, ErrorState } from "../States/States";
import { VerdictSkeleton } from "../Verdict/Verdict";
import styles from "./CodeMap.module.css";
import { CodePanel } from "./CodePanel";
import { CodePicture } from "./CodePicture";
import { domId, matches, numbers, statusLine, TYPES, TypeIcon } from "./parts";

const PICTURE_MAX = 40; // more parts than this and the picture would be unreadable
const ROOT_SNIPPET = "LLMOPS_CODE_MAP_ROOT=/path/to/your/app";
const RAN_AS: Record<string, string> = { http_server: "route", task: "task", llm: "llm_call" };

/** "All code": every part the scan found in the code, and which of them ran (docs/APP_MAP.md Part 2). */
export function CodeMap({ app, env, range }: { app: string; env?: string; range: Range }) {
  const q = useCodeMap(app, env, range, true);
  if (q.isPending)
    return (
      <>
        <VerdictSkeleton />
        <span className="visually-hidden">{en.states.loading}</span>
      </>
    );
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (q.data.state === "off") return <Off />;
  if (q.data.state === "unreadable" || !q.data.map) return <EmptyState body={en.codeMap.unreadable} />;
  return <Loaded answer={q.data} graph={q.data.map} inRange={en.inRange[range]} />;
}

function Off() {
  const t = en.codeMap.off;
  return (
    <section className={styles.hint}>
      <p className={styles.lead}>{t.body}</p>
      <p>{t.how}</p>
      <CodeSnippet code={ROOT_SNIPPET} label={t.snippetLabel} />
      <p className={styles.muted}>{t.note}</p>
    </section>
  );
}

function Loaded({ answer, graph: g, inRange }: { answer: CodeMapAnswer; graph: CodeGraph; inRange: string }) {
  const t = en.codeMap;
  const wide = useWide();
  const [params, setParams] = useSearchParams();
  const [words, setWords] = useState("");
  const raw = params.get("type") ?? "";
  const type = (TYPES as readonly string[]).includes(raw) ? raw : "all";
  const selected = params.get("part");
  const names = useMemo(() => new Map(g.nodes.map((n) => [n.id, n.label])), [g]);
  const shown = g.nodes.filter((n) => (type === "all" || n.type === type) && matches(n, words));
  const ids = new Set(shown.map((n) => n.id));
  const pictureOk = wide && shown.length > 0 && shown.length <= PICTURE_MAX;
  const view = pictureOk && params.get("view") !== "list" ? "picture" : "list";
  const tooBig = wide && shown.length > PICTURE_MAX;
  const never = g.nodes.filter((n) => n.runtime?.status === "never_seen").length;
  const noData = g.nodes.length > 0 && g.nodes.every((n) => n.runtime?.reason === "no_app_data");
  const checked = g.nodes.some((n) => n.runtime?.status === "seen");

  function set(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value === null) next.delete(key);
      else next.set(key, value);
    }
    setParams(next, { replace: true });
  }

  // Escape closes the open details and puts the focus back on the part that opened them.
  useEffect(() => {
    if (!selected) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      set({ part: null });
      document.getElementById(domId("part", selected))?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const toggle = (id: string) => set({ part: selected === id ? null : id });
  function openPart(id: string) {
    if (!ids.has(id)) setWords(""); // a part hidden by Show or Find: show everything again
    set({ part: id, type: ids.has(id) ? (type === "all" ? null : type) : null });
    window.requestAnimationFrame(() => document.getElementById(domId("part", id))?.focus());
  }
  const open = g.nodes.find((n) => n.id === selected);
  const panel = (n: CodeNode) => <CodePanel node={n} edges={g.edges} names={names} range={inRange} onOpen={openPart} onClose={() => toggle(n.id)} />;

  return (
    <>
      <div className={styles.answer} aria-live="polite">
        <p className={styles.lead}>{t.answer.parts(g.nodes.length)}</p>
        {noData ? (
          <p className={styles.headline}>{t.answer.noData(inRange)}</p>
        ) : never > 0 ? (
          <p className={styles.headline}>{t.answer.never(never, inRange)}</p>
        ) : checked ? (
          <p className={styles.headline}>{t.answer.allRan(inRange)}</p>
        ) : null}
        <p className={styles.muted}>
          {t.answer.readOnly} {t.answer.unresolved(g.stats.unresolved_calls)}
        </p>
        {g.stats.truncated ? <p className={styles.muted}>{t.answer.partial}</p> : null}
      </div>
      <div className={styles.controls}>
        <label className={styles.field}>
          {t.controls.show}
          <select className={styles.input} value={type} onChange={(e) => set({ type: e.target.value === "all" ? null : e.target.value })}>
            <option value="all">{t.controls.everything(g.nodes.length)}</option>
            {TYPES.filter((k) => (g.stats.nodes_by_type[k] ?? 0) > 0).map((k) => (
              <option key={k} value={k}>
                {t.controls.kind(t.types[k] ?? k, g.stats.nodes_by_type[k] ?? 0)}
              </option>
            ))}
          </select>
        </label>
        <label className={styles.field}>
          {t.controls.find}
          <input className={styles.input} type="search" value={words} placeholder={t.controls.findHint} onChange={(e) => setWords(e.target.value)} />
        </label>
        {pictureOk ? (
          <Segmented
            name={t.controls.view}
            value={view}
            options={[
              { value: "picture", label: t.controls.picture },
              { value: "list", label: t.controls.list },
            ]}
            onChange={(v) => set({ view: v === "picture" ? null : v })}
          />
        ) : null}
      </div>
      {tooBig ? <p className={styles.muted}>{t.picture.tooBig(shown.length, PICTURE_MAX)}</p> : null}
      <section aria-labelledby="parts-title" className={styles.section}>
        <h2 id="parts-title" className={styles.title}>
          {t.list.title}
        </h2>
        {shown.length === 0 ? (
          <p className={styles.muted}>{t.list.empty}</p>
        ) : view === "picture" ? (
          <>
            <CodePicture nodes={shown} edges={g.edges.filter((e) => ids.has(e.from) && ids.has(e.to))} selected={selected} onSelect={toggle} />
            {open && ids.has(open.id) ? panel(open) : null}
          </>
        ) : (
          <ol className={styles.list}>
            {shown.map((n) => (
              <li key={n.id} className={selected === n.id ? `${styles.item} ${styles.open}` : styles.item}>
                <Row node={n} open={selected === n.id} onToggle={() => toggle(n.id)} />
                {selected === n.id ? panel(n) : null}
              </li>
            ))}
          </ol>
        )}
      </section>
      {answer.unmapped.length > 0 ? (
        <section aria-labelledby="unmapped-title" className={styles.section}>
          <h2 id="unmapped-title" className={styles.title}>
            {t.unmapped.title}
          </h2>
          <p className={styles.muted}>{t.unmapped.body}</p>
          <ul className={styles.list}>
            {answer.unmapped.map((u) => (
              <li key={u.step_id} className={styles.item}>
                <div className={styles.row}>
                  <TypeIcon type={RAN_AS[u.kind] ?? "function"} />
                  <span>{u.title}</span>
                  <span className={styles.status}>{t.unmapped.ran(u.calls)}</span>
                  <span className={`${styles.facts} ${styles.rowFacts}`}>{t.unmapped[u.reason]}</span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {g.warnings.length > 0 ? (
        <Disclosure summary={t.warnings(g.warnings.length)}>
          <ul className={styles.plain}>
            {g.warnings.map((w, i) => (
              <li key={`${w.file}-${i}`} className={styles.mono}>
                {w.file ? `${w.file}: ${w.message}` : w.message}
              </li>
            ))}
          </ul>
        </Disclosure>
      ) : null}
    </>
  );
}

function Row({ node: n, open, onToggle }: { node: CodeNode; open: boolean; onToggle: () => void }) {
  const r = n.runtime ?? null;
  const never = r?.status === "never_seen";
  const where = n.file && n.line ? `${n.file}:${n.line}` : null;
  const facts = [en.codeMap.type[n.type] ?? n.type, where, ...(r && r.status === "seen" ? numbers(r).slice(0, 2) : [])].filter(Boolean);
  // Only the part's name is inside the button; its ::after stretches over the row, so a click anywhere opens it.
  return (
    <div className={styles.row}>
      <TypeIcon type={n.type} />
      <button
        type="button"
        id={domId("part", n.id)}
        className={styles.name}
        aria-expanded={open}
        aria-controls={domId("panel", n.id)}
        aria-describedby={domId("facts", n.id)}
        onClick={onToggle}
      >
        {n.label}
      </button>
      <span className={never ? `${styles.never} ${styles.neverPill}` : styles.status}>{statusLine(r)}</span>
      <span id={domId("facts", n.id)} className={`${styles.facts} ${styles.rowFacts}`}>
        {facts.join(" · ")}
      </span>
    </div>
  );
}
