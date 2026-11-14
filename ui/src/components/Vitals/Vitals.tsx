import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Summary } from "../../api/models";
import { en } from "../../copy/en";
import { CountUp } from "../CountUp/CountUp";
import { QUALITY_DOCS } from "../../lib/links";
import { duration, money, percent, pointDiff } from "../../lib/format";
import styles from "./Vitals.module.css";

type Vitals = Summary["vitals"];
type Range = Summary["range"];
const o = en.overview;

export interface VitalText {
  title: string;
  value: string;
  approx?: boolean;
  wordy?: boolean; // the value is words, not a number ("Not measured yet"): smaller, so it never outshouts real numbers
  caption: string;
  compare: string[];
  action?: { label: string; href: string; internal?: boolean }; // internal: a screen of this app
}

/** Every number with its comparison (P5); no usual value means we say so, never a made-up one. */
export function vitalTexts(v: Vitals, range: Range, qualityTo?: string): VitalText[] {
  return [reliability(v.reliability, range), speed(v.speed), spend(v.ai_spend, range), quality(v.quality, qualityTo)];
}

function reliability(r: Vitals["reliability"], range: Range): VitalText {
  if (r.ok_ratio === null) {
    return {
      title: o.reliability.title,
      value: o.reliability.none,
      wordy: true,
      caption: o.reliability.noneCaption(en.inRange[range]),
      compare: [],
    };
  }
  const since = o.since[range];
  let compare = o.noUsual;
  if (r.previous_ok_ratio !== null) {
    const diff = pointDiff(r.ok_ratio, r.previous_ok_ratio);
    compare = diff === "0.0%" ? o.same(since) : o.change(diff, r.ok_ratio > r.previous_ok_ratio, since);
  }
  return { title: o.reliability.title, value: percent(r.ok_ratio), caption: o.reliability.caption, compare: [compare] };
}

function speed(s: Vitals["speed"]): VitalText {
  if (s.typical_ms === null) {
    return { title: o.speed.title, value: o.reliability.none, wordy: true, caption: o.speed.caption, compare: [] };
  }
  const compare: string[] = [];
  if (s.slow_ms !== null) compare.push(o.speed.slowest(duration(s.slow_ms)));
  compare.push(s.usual_slow_ms !== null ? o.speed.usual(duration(s.usual_slow_ms)) : o.noUsual);
  return { title: o.speed.title, value: duration(s.typical_ms), approx: s.approx, caption: o.speed.caption, compare };
}

function spend(a: Vitals["ai_spend"], range: Range): VitalText {
  const caption = o.spend.caption(en.inRange[range]);
  if (a.calls === 0) {
    return { title: o.spend.title, value: money(0), caption, compare: [o.spend.none(en.inRange[range])] };
  }
  const compare: string[] = [];
  if (a.per_request_usd !== null) compare.push(o.spend.perRequest(money(a.per_request_usd)));
  compare.push(a.usual_cost_usd !== null ? o.spend.usual(money(a.usual_cost_usd), o.per[range]) : o.noUsual);
  return { title: o.spend.title, value: money(a.cost_usd), caption, compare };
}

function quality(q: Vitals["quality"], qualityTo?: string): VitalText {
  if (!q) {
    return {
      title: o.quality.title,
      value: o.quality.none,
      wordy: true,
      caption: o.quality.noneBody,
      compare: [],
      action: { label: o.quality.setUp, href: QUALITY_DOCS },
    };
  }
  const score = Math.round(q.score);
  let compare: string = o.quality.first;
  if (q.previous_score !== null) {
    const diff = score - Math.round(q.previous_score);
    compare = diff === 0 ? o.quality.same : o.quality.change(Math.abs(diff), diff > 0);
  }
  return {
    title: o.quality.title,
    value: `${score} ${o.quality.outOf}`,
    caption: o.quality.caption[q.kind],
    compare: [compare],
    action: qualityTo && q.previous_version ? { label: o.quality.compareVersions, href: qualityTo, internal: true } : undefined,
  };
}

/** Four open blocks separated by hairlines, not boxed cards (DESIGN_SYSTEM Section 4). */
export function VitalsRow({ vitals, range, qualityTo }: { vitals: Vitals; range: Range; qualityTo?: string }) {
  return (
    <section aria-label={o.vitals} className={styles.row}>
      {vitalTexts(vitals, range, qualityTo).map((v) => (
        <Vital key={v.title} v={v} />
      ))}
    </section>
  );
}

function Vital({ v }: { v: VitalText }): ReactNode {
  return (
    <div className={styles.vital} data-vital={v.title}>
      <h2 className={styles.title}>{v.title}</h2>
      <p className={`${styles.value} ${v.wordy ? styles.wordy : ""}`}>
        {v.approx ? <span className={styles.about}>{o.about} </span> : null}
        <CountUp text={v.value} />
      </p>
      <p className={styles.caption}>{v.caption}</p>
      {v.compare.map((line) => (
        <p key={line} className={styles.compare}>
          {line}
        </p>
      ))}
      {v.action?.internal ? (
        <Link className={styles.action} to={v.action.href}>
          {v.action.label}
        </Link>
      ) : v.action ? (
        <a className={styles.action} href={v.action.href} target="_blank" rel="noreferrer">
          {v.action.label}
        </a>
      ) : null}
    </div>
  );
}

export function VitalsSkeleton() {
  return (
    <div className={styles.row} aria-hidden="true">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className={styles.vital}>
          <span className={`${styles.bone} ${styles.boneTitle}`} />
          <span className={`${styles.bone} ${styles.boneValue}`} />
          <span className={`${styles.bone} ${styles.boneLine}`} />
        </div>
      ))}
    </div>
  );
}
