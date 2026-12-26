import { X } from "lucide-react";
import type { CodeEdge, CodeNode } from "../../api/models";
import { en } from "../../copy/en";
import styles from "./CodeMap.module.css";
import { domId, numbers, statusLine, why } from "./parts";

const OUT: Record<CodeEdge["type"], "calls" | "starts" | "uses"> = { calls: "calls", enqueues: "starts", uses: "uses" };
const IN: Record<CodeEdge["type"], "calledBy" | "startedBy" | "usedBy"> = { calls: "calledBy", enqueues: "startedBy", uses: "usedBy" };

interface Props {
  node: CodeNode;
  edges: CodeEdge[];
  names: Map<string, string>;
  range: string;
  onOpen: (id: string) => void;
  onClose: () => void;
}

/** Everything about one part: where it is, what it does, what it ran like, and its arrows. */
export function CodePanel({ node: n, edges, names, range, onOpen, onClose }: Props) {
  const t = en.codeMap.panel;
  const groups = new Map<string, string[]>();
  for (const e of edges) {
    const key = e.from === n.id ? OUT[e.type] : e.to === n.id ? IN[e.type] : null;
    const other = e.from === n.id ? e.to : e.from;
    if (key && names.has(other)) groups.set(key, [...(groups.get(key) ?? []), other]);
  }
  const r = n.runtime ?? null;
  const lines = n.lines ?? [];
  const reason = why(r, range);
  return (
    <div id={domId("panel", n.id)} className={styles.panel} role="region" aria-label={n.label}>
      <div className={styles.panelHead}>
        <p className={styles.status}>{statusLine(r)}</p>
        <button type="button" className={styles.close} onClick={onClose} aria-label={t.close}>
          <X aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
        </button>
      </div>
      {r && r.status === "seen" ? <p className={styles.facts}>{[t.numbers(range), ...numbers(r)].join(" · ")}</p> : null}
      {reason ? <p className={styles.facts}>{reason}</p> : null}
      <div>
        <p className={styles.sub}>{t.summary}</p>
        <p>{n.summary}</p>
        <p className={styles.facts}>{n.summary_source === "docstring" ? t.fromDoc : t.made}</p>
      </div>
      {n.file && n.line ? (
        <div>
          <p className={styles.sub}>{t.where}</p>
          <p className={styles.mono}>{t.place(n.file, n.line)}</p>
          {n.function ? <p className={styles.mono}>{n.function}</p> : null}
          {lines.length > 1 ? <p className={styles.facts}>{t.lines(lines.join(", "))}</p> : null}
          {n.path_complete === false ? <p className={styles.facts}>{t.pathCut}</p> : null}
        </div>
      ) : null}
      {(["calls", "starts", "uses", "calledBy", "startedBy", "usedBy"] as const).map((key) =>
        groups.has(key) ? (
          <div key={key}>
            <p className={styles.sub}>{t[key]}</p>
            <ul className={styles.plain}>
              {(groups.get(key) ?? []).map((id) => (
                <li key={id}>
                  <button type="button" className={styles.link} onClick={() => onOpen(id)} aria-label={t.open(names.get(id) ?? id)}>
                    {names.get(id)}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : null,
      )}
    </div>
  );
}
