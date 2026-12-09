import { OctagonX } from "lucide-react";
import type { KeyboardEvent } from "react";
import type { MapEdge, MapStep } from "../../api/models";
import { en } from "../../copy/en";
import { layout } from "./layout";
import { caption, weight, type Show } from "./show";
import styles from "./StepMap.module.css";

const BOX_W = 176;
const BOX_H = 92; // room for a step name on two lines (padding 16 + 2 x 22 + caption 18 + bar + gaps)
const GAP_X = 56;
const GAP_Y = 16;
const PAD = 8;

const x = (col: number) => PAD + col * (BOX_W + GAP_X);
const y = (row: number) => PAD + row * (BOX_H + GAP_Y);

interface Props {
  steps: MapStep[];
  edges: MapEdge[];
  show: Show;
  selected: string | null;
  onSelect: (id: string) => void;
}

/** The steps as boxes in columns (what starts work on the left), arrows as lines behind them.
 * Every box is a real button in reading order, so Tab reaches all of them; the arrow keys are an
 * extra. The lines are decoration: the details text lists what calls what (docs/APP_MAP.md 4.3). */
export function StepMap({ steps, edges, show, selected, onSelect }: Props) {
  const l = layout(steps.map((s) => s.id), edges.map((e) => ({ from: e.from, to: e.to })));
  const byId = new Map(steps.map((s) => [s.id, s]));
  const at = new Map(l.places.map((p) => [p.id, p]));
  const ordered = [...l.places].sort((a, b) => a.col - b.col || a.row - b.row);
  const forward = l.links.filter((k) => !k.back);
  const biggest = Math.max(...steps.map((s) => weight(s, show)), 0);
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
    document.getElementById(`step-${target}`)?.focus();
  }

  return (
    <div className={styles.scroller} role="region" aria-label={en.map.picture.label} tabIndex={0}>
      <p className={styles.note}>{en.map.picture.scroll}</p>
      <div className={styles.canvas} style={{ width, height }}>
        <svg className={styles.lines} width={width} height={height} aria-hidden="true" focusable="false">
          <defs>
            {[
              ["arrow", "var(--muted)"],
              ["arrow-on", "var(--accent)"],
            ].map(([id, color]) => (
              <marker key={id} id={`step-map-${id}`} markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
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
                className={onPath ? `${styles.line} ${styles.onPath}` : styles.line}
                d={`M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`}
                markerEnd={`url(#step-map-${onPath ? "arrow-on" : "arrow"})`}
              />
            );
          })}
        </svg>
        {ordered.map((p) => {
          const s = byId.get(p.id) as MapStep;
          const open = selected === s.id;
          const failing = s.failed > 0 && s.failed_ratio >= 0.05;
          const classes = [styles.box, open ? styles.selected : "", failing ? styles.failing : ""].join(" ").trim();
          return (
            <div key={s.id} className={classes} style={{ left: x(p.col), top: y(p.row), width: BOX_W, height: BOX_H }}>
              <button
                type="button"
                id={`step-${s.id}`}
                className={styles.name}
                title={s.title}
                aria-expanded={open}
                aria-controls={`panel-${s.id}`}
                aria-describedby={`caption-${s.id}`}
                onClick={() => onSelect(s.id)}
                onKeyDown={(e) => onKey(e, s.id)}
              >
                {s.title}
              </button>
              <span id={`caption-${s.id}`} className={styles.caption}>
                {failing ? (
                  <span className={styles.failed}>
                    <OctagonX aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
                    {caption(s, "failures")}
                  </span>
                ) : (
                  caption(s, show)
                )}
              </span>
              <span className={styles.track} aria-hidden="true">
                <span className={styles.bar} style={{ width: `${biggest > 0 ? Math.max((weight(s, show) / biggest) * 100, 1) : 0}%` }} />
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
