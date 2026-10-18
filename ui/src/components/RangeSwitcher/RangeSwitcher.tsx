import type { Range } from "../../api/models";
import { en } from "../../copy/en";
import { RANGES } from "../../lib/url";
import styles from "./RangeSwitcher.module.css";

interface Props {
  value: Range;
  onChange: (range: Range) => void;
}

/** Segmented control on wide screens, a native select on phones (fits 320 px without scrolling). */
export function RangeSwitcher({ value, onChange }: Props) {
  return (
    <div className={styles.wrap}>
      <div className={styles.segmented} role="group" aria-label={en.shell.range}>
        {RANGES.map((r) => (
          <button
            key={r}
            type="button"
            className={styles.segment}
            aria-pressed={value === r}
            onClick={() => onChange(r)}
          >
            {en.shell.ranges[r]}
          </button>
        ))}
      </div>
      <label className={styles.compact}>
        <span className="visually-hidden">{en.shell.range}</span>
        <select value={value} onChange={(e) => onChange(e.target.value as Range)}>
          {RANGES.map((r) => (
            <option key={r} value={r}>
              {en.shell.ranges[r]}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
