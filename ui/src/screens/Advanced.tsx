import { CircleCheck, CircleMinus, OctagonX } from "lucide-react";
import { useAdvanced } from "../api/hooks";
import type { Advanced as Info, Component } from "../api/models";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { ErrorState } from "../components/States/States";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import styles from "./Advanced.module.css";

const t = en.advanced;

const LOOK = {
  ok: { icon: CircleCheck, tone: "good" },
  down: { icon: OctagonX, tone: "bad" },
  not_running: { icon: CircleMinus, tone: "muted" },
  not_configured: { icon: CircleMinus, tone: "muted" },
} as const;

/** One sentence: broken parts first; optional tools that are simply off are not a problem (P4). */
export function advancedAnswer(info: Info): string {
  const broken = info.components.filter((c) => c.state === "down" || (!c.optional && c.state !== "ok"));
  if (broken.length) return t.answer.problem(broken.map((c) => t.parts.name[c.name]).join(", "));
  if (info.components.some((c) => c.optional && c.state !== "ok")) return t.answer.optional;
  return t.answer.ok;
}

/** PRODUCT_UX 5.8: a plain list - component health, Grafana (only when reachable), raw metrics,
 * API docs, server version. Short, no marketing. Technical words are allowed on this page. */
export function Advanced() {
  const info = useAdvanced();
  return (
    <>
      <ScreenTitle question={en.questions.advanced} />
      <div className={styles.screen} aria-busy={info.isPending}>
        {info.isPending ? (
          <>
            <VerdictSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : info.isError ? (
          <ErrorState error={info.error} onRetry={() => void info.refetch()} />
        ) : (
          <Body info={info.data} />
        )}
      </div>
    </>
  );
}

function Body({ info }: { info: Info }) {
  const off = info.components.some((c) => c.optional && c.state === "not_running");
  return (
    <>
      <p className={styles.headline} aria-live="polite">
        {advancedAnswer(info)}
      </p>
      <section aria-labelledby="parts-title" className={styles.section}>
        <h2 id="parts-title" className={styles.title}>
          {t.parts.title}
        </h2>
        <ul className={styles.list}>
          {info.components.map((c) => (
            <Part key={c.name} c={c} />
          ))}
        </ul>
        {off ? <p className={styles.muted}>{t.parts.start}</p> : null}
      </section>
      <section aria-labelledby="links-title" className={styles.section}>
        <h2 id="links-title" className={styles.title}>
          {t.links.title}
        </h2>
        <ul className={styles.list}>
          {info.links.map((link) => (
            <li key={link.kind}>
              <a className={styles.link} href={link.url} target="_blank" rel="noreferrer">
                {t.links[link.kind]}
                <span className="visually-hidden"> {t.links.newTab}</span>
              </a>
            </li>
          ))}
        </ul>
      </section>
      <section aria-labelledby="server-title" className={styles.section}>
        <h2 id="server-title" className={styles.title}>
          {t.server.title}
        </h2>
        <dl className={styles.facts}>
          <dt>{t.server.address}</dt>
          <dd>{info.server_url}</dd>
          <dt>{t.server.version}</dt>
          <dd>{info.version}</dd>
        </dl>
      </section>
      <section aria-labelledby="keys-title" className={styles.section}>
        <h2 id="keys-title" className={styles.title}>
          {t.keys.title}
        </h2>
        <p className={styles.muted}>{t.keys.intro}</p>
        <dl className={styles.facts}>
          {t.keys.list.map(([keys, screen]) => (
            <div key={keys} className={styles.pair}>
              <dt>
                <kbd className={styles.kbd}>{keys}</kbd>
              </dt>
              <dd>{screen}</dd>
            </div>
          ))}
        </dl>
      </section>
    </>
  );
}

function Part({ c }: { c: Component }) {
  const { icon: Icon, tone } = LOOK[c.state];
  return (
    <li className={styles.part} data-part={c.name}>
      <span className={styles.name}>
        {t.parts.name[c.name]}
        {c.optional ? <span className={styles.muted}> {t.parts.optional}</span> : null}
      </span>
      <span className={`${styles.state} ${styles[tone]}`}>
        <Icon aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
        {t.parts.state[c.state]}
      </span>
      {c.detail && c.state === "down" ? <span className={styles.why}>{t.parts.why(c.detail)}</span> : null}
    </li>
  );
}
