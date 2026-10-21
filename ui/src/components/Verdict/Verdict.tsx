import { Link } from "react-router-dom";
import type { Summary } from "../../api/models";
import { en } from "../../copy/en";
import { clockTime } from "../../lib/format";
import { StatusBadge } from "../StatusBadge/StatusBadge";
import styles from "./Verdict.module.css";

/** One sentence that answers "Is my app OK right now?" (P1). Server sends the level; wording is ours. */
export function verdictText(s: Summary, total?: number): { headline: string; detail: string } {
  const top = s.insights.find((i) => i.id === s.verdict.top_insight_id) ?? s.insights[0];
  // The summary carries the top three; the full count comes from the open findings list.
  const open = Math.max(total ?? 0, s.insights.filter((i) => i.status === "open").length);
  switch (s.verdict.level) {
    case "ok":
      return {
        headline: en.verdict.ok.headline,
        detail: en.verdict.ok.detail(s.app, s.requests_total, en.inRange[s.range]),
      };
    case "attention":
      return {
        headline: en.verdict.attention.headline(Math.max(open, 1)),
        detail: top ? en.verdict.attention.detail(top.title) : "",
      };
    case "critical":
      return { headline: en.verdict.critical.headline(s.app), detail: top?.title ?? "" };
    case "silent": {
      const minutes = s.verdict.silent_minutes ?? 10;
      const since = clockTime(s.generated_at - minutes * 60, s.generated_at);
      return {
        headline: en.verdict.silent.headline(s.app, minutes),
        detail: en.verdict.silent.detail(since),
      };
    }
    case "no_data":
      return { headline: en.verdict.noData.headline(s.app), detail: en.verdict.noData.detail };
  }
}

export function Verdict({ summary, total }: { summary: Summary; total?: number }) {
  const { headline, detail } = verdictText(summary, total);
  return (
    <div className={styles.verdict} data-level={summary.verdict.level}>
      <StatusBadge level={summary.verdict.level} />
      <p className={styles.headline}>{headline}</p>
      {detail ? <p className={styles.detail}>{detail}</p> : null}
      {summary.verdict.level === "no_data" ? (
        <Link className={styles.action} to="/setup">
          {en.verdict.noData.action}
        </Link>
      ) : null}
    </div>
  );
}

export function VerdictSkeleton() {
  return (
    <div className={styles.verdict} aria-hidden="true">
      <span className={`${styles.bone} ${styles.boneBadge}`} />
      <span className={`${styles.bone} ${styles.boneHeadline}`} />
      <span className={`${styles.bone} ${styles.boneDetail}`} />
    </div>
  );
}
