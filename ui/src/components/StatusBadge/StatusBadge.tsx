import { CheckCircle2, Info, OctagonX, TriangleAlert } from "lucide-react";
import type { Verdict } from "../../api/models";
import { en } from "../../copy/en";
import styles from "./StatusBadge.module.css";

type Level = Verdict["level"];

const LOOK: Record<Level, { icon: typeof Info; tone: "good" | "warn" | "bad" | "info" }> = {
  ok: { icon: CheckCircle2, tone: "good" },
  attention: { icon: TriangleAlert, tone: "warn" },
  critical: { icon: OctagonX, tone: "bad" },
  silent: { icon: OctagonX, tone: "bad" },
  no_data: { icon: Info, tone: "info" },
};

/** Status is always icon + word + color, never color alone (DESIGN_SYSTEM Section 2). */
export function StatusBadge({ level, word }: { level: Level; word?: string }) {
  const { icon: Icon, tone } = LOOK[level];
  return (
    <span className={`${styles.badge} ${styles[tone]}`} data-level={level}>
      <Icon aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
      {word ?? en.status[level]}
    </span>
  );
}
