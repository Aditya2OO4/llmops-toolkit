import { useState, type CSSProperties } from "react";
import type { Summary } from "../../api/models";
import { en } from "../../copy/en";
import { clockTime } from "../../lib/format";
import styles from "./Pulse.module.css";

type PulseData = Summary["pulse"];
type Health = "normal" | "slow" | "failing" | "silent";

const FAILING_SHARE = 0.02; // same rule as the server's Pulse summary (ERR-001 floor)

export function minuteHealth(m: PulseData["minutes"][number]): Health {
  if (m.requests === 0) return "silent";
  if (m.failed / m.requests >= FAILING_SHARE) return "failing";
  return m.slow ? "slow" : "normal";
}

/**
 * The signature element (PRODUCT_UX Section 4): one tick per minute for the last hour.
 * Height = requests relative to the busiest minute; color + a dot for failing; a gap for silence.
 */
export function Pulse({ pulse }: { pulse: PulseData }) {
  const busiest = Math.max(1, ...pulse.minutes.map((m) => m.requests));
  const text = en.overview.pulse.summary(pulse.summary);
  const newest = pulse.minutes.at(-1)?.ts;
  // Pointing at a minute names it; the text summary below stays the accessible equivalent.
  const [near, setNear] = useState<number | null>(null);
  const shown = near === null ? undefined : pulse.minutes[near];
  return (
    <figure className={styles.pulse}>
      <div
        className={styles.ticks}
        role="img"
        aria-label={`${en.overview.pulse.label}. ${text}`}
        data-near={near === null ? undefined : ""}
        onPointerLeave={() => setNear(null)}
      >
        {shown ? (
          <span
            className={styles.tip}
            style={{ left: `${(((near ?? 0) + 0.5) / pulse.minutes.length) * 100}%` }}
            aria-hidden="true"
          >
            {en.overview.pulse.tick(clockTime(shown.ts), shown.requests, shown.failed)}
          </span>
        ) : null}
        {pulse.minutes.map((m, i) => {
          const health = minuteHealth(m);
          return (
            <span
              key={m.ts}
              className={styles.column}
              data-health={health}
              data-active={i === near ? "" : undefined}
              onPointerEnter={() => setNear(i)}
            >
              {health === "silent" ? null : (
                <span
                  className={`${styles.tick} ${m.ts === newest ? styles.newest : ""}`}
                  style={{ height: `${Math.max(6, (m.requests / busiest) * 100)}%`, "--i": i } as CSSProperties}
                />
              )}
              {health === "failing" ? <span className={styles.dot} /> : null}
            </span>
          );
        })}
      </div>
      <figcaption className={styles.caption} aria-hidden="true">
        <span>{text}</span>
        {pulse.summary.slow || pulse.summary.failing ? (
          <span className={styles.legend}>
            {pulse.summary.slow ? (
              <span className={styles.key} data-health="slow">
                <span className={styles.swatch} />
                {en.overview.pulse.legend.slow}
              </span>
            ) : null}
            {pulse.summary.failing ? (
              <span className={styles.key} data-health="failing">
                <span className={styles.swatch} />
                {en.overview.pulse.legend.failing}
              </span>
            ) : null}
          </span>
        ) : null}
      </figcaption>
    </figure>
  );
}

export function PulseSkeleton() {
  return <div className={styles.skeleton} aria-hidden="true" />;
}
