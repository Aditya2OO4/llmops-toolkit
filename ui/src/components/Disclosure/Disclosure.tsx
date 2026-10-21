import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import styles from "./Disclosure.module.css";

/** "Details" fold (DESIGN_SYSTEM Section 5): native details/summary, so keyboard and screen
 * readers work without extra code. Technical words are allowed inside. */
export function Disclosure({ summary, children }: { summary: ReactNode; children: ReactNode }) {
  return (
    <details className={styles.details}>
      <summary className={styles.summary}>
        <ChevronRight aria-hidden="true" className={styles.chevron} strokeWidth={1.75} />
        {summary}
      </summary>
      <div className={styles.body}>{children}</div>
    </details>
  );
}
