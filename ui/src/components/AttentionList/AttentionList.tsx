import { Info, OctagonX, TriangleAlert } from "lucide-react";
import { Link } from "react-router-dom";
import type { Insight } from "../../api/models";
import { en } from "../../copy/en";
import styles from "./AttentionList.module.css";

const LOOK = {
  action: { icon: OctagonX, tone: "bad" },
  look: { icon: TriangleAlert, tone: "warn" },
  fyi: { icon: Info, tone: "info" },
} as const;

const SCREEN: Record<Insight["evidence"]["links"][number]["kind"], string> = {
  requests: "requests",
  logs: "requests", // logs are shown inside each request's story
  ai: "ai",
  quality: "quality",
};

/** Where an evidence link goes, keeping the environment and range of the current view. */
export function evidenceHref(app: string, link: Insight["evidence"]["links"][number], keep: string): string {
  const params = new URLSearchParams(keep);
  for (const [k, v] of Object.entries(link.query)) params.set(k, v);
  const qs = params.toString();
  return `/apps/${encodeURIComponent(app)}/${SCREEN[link.kind]}${qs ? `?${qs}` : ""}`;
}

/** Overview's top findings: severity (icon + word), the finding, and a link to its evidence (P6). */
export function AttentionList({ app, insights, keep }: { app: string; insights: Insight[]; keep: string }) {
  const t = en.overview.attention;
  return (
    <section aria-labelledby="attention-title" className={styles.section}>
      <div className={styles.head}>
        <h2 id="attention-title" className={styles.title}>
          {t.title(insights.length)}
        </h2>
        {insights.length ? (
          <Link className={styles.all} to={`/apps/${encodeURIComponent(app)}/attention${keep}`}>
            {t.seeAll}
          </Link>
        ) : null}
      </div>
      {insights.length === 0 ? (
        <p className={styles.empty}>{t.empty}</p>
      ) : (
        <ul className={styles.list}>
          {insights.slice(0, 3).map((i) => {
            const { icon: Icon, tone } = LOOK[i.severity];
            const link = i.evidence.links[0];
            return (
              <li key={i.id} className={styles.item}>
                <span className={`${styles.severity} ${styles[tone]}`}>
                  <Icon aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
                  {t.severity[i.severity]}
                </span>
                <span className={styles.finding}>{i.title}</span>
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
