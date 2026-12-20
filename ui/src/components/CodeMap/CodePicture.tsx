import type { KeyboardEvent } from "react";
import type { CodeEdge, CodeNode } from "../../api/models";
import { en } from "../../copy/en";
import { layout } from "../StepMap/layout";
import pictureStyles from "../StepMap/StepMap.module.css";
import styles from "./CodeMap.module.css";
import { domId, statusLine, TypeIcon } from "./parts";

const BOX_W = 176;
const BOX_H = 108; // the App map box plus one small line for the part's type
const GAP_X = 56;
const GAP_Y = 16;
const PAD = 8;
const x = (col: number) => PAD + col * (BOX_W + GAP_X);
const y = (row: number) => PAD + row * (BOX_H + GAP_Y);

interface Props {
  nodes: CodeNode[];
  edges: CodeEdge[];
  selected: string | null;
  onSelect: (id: string) => void;
}

/** The parts as boxes in columns (endpoints and jobs on the left, what they use to the right), in the
 * same look as the App map picture. Every box is a button in reading order; the lines are decoration,
 * the details list every arrow in words. */
export function CodePicture({ nodes, edges, selected, onSelect }: Props) {
  const l = layout(
    nodes.map((n) => n.id),
    edges.map((e) => ({ from: e.from, to: e.to })),
  );
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const at = new Map(l.places.map((p) => [p.id, p]));
  const ordered = [...l.places].sort((a, b) => a.col - b.col || a.row - b.row);
  const forward = l.links.filter((k) => !k.back);
  const width = x(l.columns) - GAP_X + PAD;
  const height = y(l.rows) - GAP_Y + PAD;

  function onKey(e: KeyboardEvent, id: string) {
    const here = at.get(id);
    if (!here) return;
    let target: string | undefined;
    if (e.key === "ArrowRight") target = forward.find((k) => k.from === id)?.to;
    else if (e.key === "ArrowLeft") target = forward.find((k) => k.to === id)?.from;
    else if (e.key === "ArrowDown") target = l.places.find((p) => p.col === here.col && p.row === here.row + 1)?.id;
    else if (e.key === "ArrowUp") target = l.places.find((p) => p.col === here.col && p.row === here.row - 1)?.id;
    if (!target) return;
    e.preventDefault();
    document.getElementById(domId("part", target))?.focus();
  }

  return (
    <div className={pictureStyles.scroller} role="region" aria-label={en.codeMap.picture.label} tabIndex={0}>
      <p className={pictureStyles.note}>{en.codeMap.picture.scroll}</p>
      <div className={pictureStyles.canvas} style={{ width, height }}>
        <svg className={pictureStyles.lines} width={width} height={height} aria-hidden="true" focusable="false">
          <defs>
            {[
              ["arrow", "var(--muted)"],
              ["arrow-on", "var(--accent)"],
            ].map(([id, color]) => (
              <marker key={id} id={`code-map-${id}`} markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M0,0 L8,4 L0,8 z" style={{ fill: color }} />
              </marker>
            ))}
          </defs>
          {forward.map((k) => {
            const a = at.get(k.from);
            const b = at.get(k.to);
            if (!a || !b) return null;
            const x1 = x(a.col) + BOX_W;
            const y1 = y(a.row) + BOX_H / 2;
            const x2 = x(b.col);
            const y2 = y(b.row) + BOX_H / 2;
            const bend = (x2 - x1) / 2;
            const onPath = selected === k.from || selected === k.to;
            return (
              <path
                key={`${k.from}-${k.to}`}
                className={onPath ? `${pictureStyles.line} ${pictureStyles.onPath}` : pictureStyles.line}
                d={`M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`}
                markerEnd={`url(#code-map-${onPath ? "arrow-on" : "arrow"})`}
              />
            );
          })}
        </svg>
        {ordered.map((p) => {
          const n = byId.get(p.id) as CodeNode;
          const never = n.runtime?.status === "never_seen";
          const classes = [pictureStyles.box, selected === n.id ? pictureStyles.selected : "", never ? styles.neverBox : ""].join(" ").trim();
          return (
            <div key={n.id} className={classes} style={{ left: x(p.col), top: y(p.row), width: BOX_W, height: BOX_H }}>
              <span className={styles.boxType}>
                <TypeIcon type={n.type} />
                {en.codeMap.type[n.type]}
              </span>
              <button
                type="button"
                id={domId("part", n.id)}
                className={`${pictureStyles.name} ${styles.boxName}`}
                title={n.label}
                aria-expanded={selected === n.id}
                aria-controls={domId("panel", n.id)}
                aria-describedby={domId("box-status", n.id)}
                onClick={() => onSelect(n.id)}
                onKeyDown={(e) => onKey(e, n.id)}
              >
                {n.label}
              </button>
              <span id={domId("box-status", n.id)} className={never ? styles.never : pictureStyles.caption}>
                {statusLine(n.runtime)}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
