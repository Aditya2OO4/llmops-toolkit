import { Link } from "react-router-dom";
import type { Insight } from "../../api/models";
import { en } from "../../copy/en";
import { evidenceHref, SeverityBadge } from "../InsightItem/InsightItem";
import styles from "./AttentionList.module.css";

interface Props {
  app: string;
  insights: Insight[]; // top three, most severe first (from the summary)
  total: number; // all open, not snoozed findings
  keep: string;
}

/** Overview's top findings: severity (icon + word), the finding, and a link to its evidence (P6). */
export function AttentionList({ app, insights, total, keep }: Props) {
  const t = en.overview.attention;
  const screen = `/apps/${encodeURIComponent(app)}/attention${keep}`;
  return (
    <section aria-labelledby="attention-title" className={styles.section}>
      <div className={styles.head}>
        <h2 id="attention-title" className={styles.title}>
          {t.title(Math.max(total, insights.length))}
        </h2>
        {insights.length ? (
          <Link className={styles.all} to={screen}>
            {t.seeAll}
          </Link>
        ) : null}
      </div>
      {insights.length === 0 ? (
        <p className={styles.empty}>{t.empty}</p>
      ) : (
        <ul className={styles.list}>
          {insights.slice(0, 3).map((i) => {
            const link = i.evidence.links[0];
            return (
              <li key={i.id} className={styles.item}>
                <SeverityBadge severity={i.severity} />
                <Link className={styles.finding} to={`${screen}#${encodeURIComponent(i.id)}`}>
                  {i.title}
                </Link>
                {link ? (
                  <Link className={styles.evidence} to={evidenceHref(app, link, keep)}>
                    {link.label}
                  </Link>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
