import { useState, type PointerEvent } from "react";
import type { Range, Series } from "../../api/models";
import { en } from "../../copy/en";
import { clockTime, money } from "../../lib/format";
import { Disclosure } from "../Disclosure/Disclosure";
import styles from "./CostChart.module.css";

const VERSION = /^Prompt version (.+) started being used$/;

/** Short direct label for a change marker: "v4 started" (the full sentence is in the tooltip). */
export function markerLabel(label: string): string {
  const m = VERSION.exec(label);
  return m?.[1] ? en.ai.chart.marker(m[1]) : label;
}

/** Spend over time as bars from zero, the usual range as a faint band, labelled change markers
 * (DESIGN_SYSTEM 7). Text lives in HTML, so the SVG can stretch without distorting it. */
export function CostChart({ series, range, now }: { series: Series; range: Range; now: number }) {
  const t = en.ai.chart;
  const [hover, setHover] = useState<number | null>(null);
  const pts = series.points.map(([ts, v]) => [ts, v ?? 0] as const);
  const n = pts.length;
  const start = pts[0]?.[0] ?? now;
  const span = n * series.step_s;
  const top = Math.max(...pts.map(([, v]) => v), ...(series.usual ?? []).map(([, , hi]) => hi), 0) || 1;
  const y = (v: number) => 100 - (v / top) * 100;
  const total = pts.reduce((s, [, v]) => s + v, 0);
  const peak = pts.reduce((best, p) => (p[1] > best[1] ? p : best), pts[0] ?? [now, 0]);
  const usualBy = new Map((series.usual ?? []).map(([ts, lo, hi]) => [ts, [lo, hi] as const]));
  const summary = t.summary(t.per[range], money(total), money(peak[1]), clockTime(peak[0], now));
  const band = series.usual?.length
    ? [
        ...series.usual.map(([ts, , hi]) => `${((ts - start) / series.step_s + 0.5).toFixed(3)},${y(hi).toFixed(2)}`),
        ...[...series.usual].reverse().map(([ts, lo]) => `${((ts - start) / series.step_s + 0.5).toFixed(3)},${y(lo).toFixed(2)}`),
      ].join(" ")
    : null;

  function onMove(e: PointerEvent<HTMLDivElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const i = Math.floor(((e.clientX - box.left) / box.width) * n);
    setHover(pts[i] === undefined ? null : i);
  }

  const shown = hover === null ? null : pts[hover];
  return (
    <figure className={styles.figure}>
      <div className={styles.plot} role="img" aria-label={summary} onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
        <span className={styles.max}>{money(top)}</span>
        <svg className={styles.svg} viewBox={`0 0 ${n} 100`} preserveAspectRatio="none" aria-hidden="true">
          <line className={styles.grid} x1="0" x2={n} y1="0" y2="0" vectorEffect="non-scaling-stroke" />
          {band ? <polygon className={styles.band} points={band} /> : null}
          {pts.map(([ts, v], i) => (
            <rect
              key={ts}
              className={i === hover ? `${styles.bar} ${styles.active}` : styles.bar}
              x={i + 0.15}
              width={0.7}
              y={y(v)}
              height={100 - y(v)}
            />
          ))}
          {series.markers.map((m) => (
            <line
              key={m.ts}
              className={styles.marker}
              x1={(m.ts - start) / series.step_s}
              x2={(m.ts - start) / series.step_s}
              y1="0"
              y2="100"
              vectorEffect="non-scaling-stroke"
            />
          ))}
          <line className={styles.base} x1="0" x2={n} y1="100" y2="100" vectorEffect="non-scaling-stroke" />
        </svg>
        {series.markers.map((m) => {
          const at = ((m.ts - start) / span) * 100;
          // Past the middle the label sits left of its line, so it never runs off the chart.
          const side = at > 50 ? { right: `${100 - at}%` } : { left: `${at}%` };
          return (
            <span key={m.ts} className={at > 50 ? `${styles.markerLabel} ${styles.flip}` : styles.markerLabel} style={side} title={m.label}>
              {markerLabel(m.label)}
            </span>
          );
        })}
        {shown && hover !== null ? (
          <span
            className={styles.tip}
            // centred on the bar, but kept inside the chart at both ends
            style={{ left: `${((hover + 0.5) / n) * 100}%`, transform: `translateX(-${Math.round(((hover + 0.5) / n) * 100)}%)` }}
          >
            {clockTime(shown[0], now)}: {money(shown[1])}
          </span>
        ) : null}
      </div>
      <div className={styles.axis} aria-hidden="true">
        <span>{clockTime(start, now)}</span>
        <span>{clockTime(start + span / 2, now)}</span>
        <span>{clockTime(start + span, now)}</span>
      </div>
      <figcaption className={styles.caption}>
        {summary}
        {series.usual ? <span className={styles.key}> {t.usual}</span> : null}
      </figcaption>
      <Disclosure summary={t.numbers}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">{t.time}</th>
              <th scope="col">{t.spent}</th>
              {series.usual ? <th scope="col">{t.usualCol}</th> : null}
            </tr>
          </thead>
          <tbody>
            {pts.map(([ts, v]) => {
              const u = usualBy.get(ts);
              return (
                <tr key={ts}>
                  <td>{clockTime(ts, now)}</td>
                  <td>{money(v)}</td>
                  {series.usual ? <td>{u ? t.usualRange(money(u[0]), money(u[1])) : ""}</td> : null}
                </tr>
              );
            })}
          </tbody>
        </table>
      </Disclosure>
    </figure>
  );
}
