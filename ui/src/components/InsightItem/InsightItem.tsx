import { Info, OctagonX, TriangleAlert } from "lucide-react";
import { Link } from "react-router-dom";
import type { Insight } from "../../api/models";
import { en } from "../../copy/en";
import { clockTime, duration, money } from "../../lib/format";
import { Disclosure } from "../Disclosure/Disclosure";
import styles from "./InsightItem.module.css";

type EvidenceLink = Insight["evidence"]["links"][number];

const LOOK = {
  action: { icon: OctagonX, tone: "bad" },
  look: { icon: TriangleAlert, tone: "warn" },
  fyi: { icon: Info, tone: "info" },
} as const;

const SCREEN: Record<EvidenceLink["kind"], string> = {
  requests: "requests",
  logs: "requests", // logs are shown inside each request's story
  ai: "ai",
  quality: "quality",
};

/** Where an evidence link goes, keeping the environment and range of the current view. */
export function evidenceHref(app: string, link: EvidenceLink, keep: string): string {
  const params = new URLSearchParams(keep);
  for (const [k, v] of Object.entries(link.query)) params.set(k, v);
  const qs = params.toString();
  return `/apps/${encodeURIComponent(app)}/${SCREEN[link.kind]}${qs ? `?${qs}` : ""}`;
}

/** Severity is icon + word + color (DESIGN_SYSTEM Section 2). `quiet` drops the color when
 * there is nothing to do right now (resolved or snoozed, P4). */
export function SeverityBadge({ severity, quiet = false }: { severity: Insight["severity"]; quiet?: boolean }) {
  const { icon: Icon, tone } = LOOK[severity];
  return (
    <span className={`${styles.severity} ${styles[quiet ? "quiet" : tone]}`}>
      <Icon aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
      {en.overview.attention.severity[severity]}
    </span>
  );
}

/** "failed_share: 0.12" -> ["failed share", "12%"]. Shown only inside "How we decided". */
export function numberRow(key: string, value: number): [string, string] {
  const name = key.replace(/_/g, " ");
  if (key.endsWith("_share")) return [name, `${(value * 100).toLocaleString("en-US", { maximumFractionDigits: 1 })}%`];
  if (key.endsWith("_ms")) return [name, duration(value)];
  if (key.endsWith("_usd")) return [name, money(value)];
  return [name, value.toLocaleString("en-US", { maximumFractionDigits: 2 })];
}

const minutesSince = (ts: number, now: number) => Math.max(1, Math.round((now - ts) / 60));

interface Props {
  insight: Insight;
  app: string;
  keep: string;
  now: number;
  onSnooze?: (id: string) => void;
  snoozing?: boolean;
  /** Guard findings only: stop telling me about this visitor, or (with a route) about that page. */
  onIgnore?: (who: { client: string; route?: string }) => void;
  ignoring?: boolean;
}

/** The visitor a Guard finding is about: the `client` its evidence links point at. */
export function guardClient(i: Insight): { client: string; route?: string } | null {
  if (!i.rule_id.startsWith("GUARD-")) return null;
  const q = i.evidence.links.find((l) => l.query.client)?.query;
  return q?.client ? { client: q.client, route: q.route } : null;
}

/** One finding: what is wrong, why it matters, what to check, the evidence, and how we decided (P6, P10). */
export function InsightItem({ insight: i, app, keep, now, onSnooze, snoozing = false, onIgnore, ignoring = false }: Props) {
  const t = en.attention;
  const snoozed = i.snoozed_until !== null && i.snoozed_until > now;
  const when =
    i.status === "resolved"
      ? t.resolved(minutesSince(i.last_seen, now), minutesSince(i.first_seen, i.last_seen))
      : t.started(minutesSince(i.first_seen, now));
  const titleId = `${i.id}-title`;
  return (
    <article id={i.id} tabIndex={-1} className={styles.item} aria-labelledby={titleId}>
      <div className={styles.meta}>
        <SeverityBadge severity={i.severity} quiet={i.status === "resolved" || snoozed} />
        <span className={styles.when}>{when}</span>
      </div>
      <h3 id={titleId} className={styles.title}>
        {i.title}
      </h3>
      <div className={styles.block}>
        <h4 className={styles.label}>{t.why}</h4>
        <p>{i.why_it_matters}</p>
      </div>
      <div className={styles.block}>
        <h4 className={styles.label}>{t.check}</h4>
        <ul className={styles.checks}>
          {i.what_to_check.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      </div>
      <div className={styles.actions}>
        {i.evidence.links.length ? (
          <ul className={styles.chips} aria-label={t.evidence}>
            {i.evidence.links.map((link) => (
              <li key={link.label}>
                <Link className={styles.chip} to={evidenceHref(app, link, keep)}>
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
        ) : null}
        {i.status === "open" && onIgnore && guardClient(i) ? (
          <>
            <button
              type="button"
              className={styles.snooze}
              onClick={() => !ignoring && onIgnore({ client: guardClient(i)?.client ?? "" })}
              aria-disabled={ignoring}
            >
              {ignoring ? t.guard.ignoring : t.guard.ignore}
            </button>
            {i.rule_id === "GUARD-002" ? (
              <button
                type="button"
                className={styles.snooze}
                onClick={() => !ignoring && onIgnore(guardClient(i) ?? { client: "" })}
                aria-disabled={ignoring}
              >
                {t.guard.expected}
              </button>
            ) : null}
          </>
        ) : null}
        {i.status === "open" && !snoozed && onSnooze ? (
          <button
            type="button"
            className={styles.snooze}
            onClick={() => !snoozing && onSnooze(i.id)}
            aria-disabled={snoozing}
          >
            {snoozing ? t.snoozing : t.snooze}
          </button>
        ) : null}
      </div>
      {snoozed && i.snoozed_until !== null ? (
        <p className={styles.snoozed}>{t.snoozedUntil(clockTime(i.snoozed_until, now))}</p>
      ) : null}
      <Disclosure summary={t.howDecided}>
        <p className={styles.how}>{i.how_decided}</p>
        <dl className={styles.numbers} aria-label={t.numbers}>
          {Object.entries(i.evidence.numbers).map(([k, v]) => {
            const [name, value] = numberRow(k, v);
            return (
              <div key={k} className={styles.number}>
                <dt>{name}</dt>
                <dd>{value}</dd>
              </div>
            );
          })}
        </dl>
        <p>{t.howNote(i.rule_id)}</p>
      </Disclosure>
    </article>
  );
}
