import type { Summary } from "../../api/models";
import { en } from "../../copy/en";
import { clockTime } from "../../lib/format";
import styles from "./ChangeList.module.css";

/** Recent changes (prompt versions first seen), newest first, so a problem can be tied to a change. */
export function ChangeList({ summary }: { summary: Summary }) {
  const t = en.overview.changes;
  const changes = [...summary.changes].sort((a, b) => b.ts - a.ts);
  return (
    <section aria-labelledby="changes-title" className={styles.section}>
      <h2 id="changes-title" className={styles.title}>
        {t.title}
      </h2>
      {changes.length === 0 ? (
        <p className={styles.empty}>{t.empty(en.inRange[summary.range])}</p>
      ) : (
        <ul className={styles.list}>
          {changes.map((c) => (
            <li key={`${c.ts}-${c.label}`} className={styles.item}>
              <time className={styles.when} dateTime={new Date(c.ts * 1000).toISOString()}>
                {clockTime(c.ts, summary.generated_at)}
              </time>
              <span>{c.label}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
