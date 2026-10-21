import styles from "./BarList.module.css";

export interface BarItem {
  key: string;
  name: string;
  note?: string; // shown muted after the name, e.g. the provider
  value: number; // bar length, relative to the largest
  valueText: string;
  detail: string;
}

/** Ranked bars (DESIGN_SYSTEM 5): name, a bar from zero, the value in words, one detail line.
 * The bar is decoration for the value text, which is always shown (never color alone). */
export function BarList({ title, items }: { title: string; items: BarItem[] }) {
  const max = Math.max(...items.map((i) => i.value), 0);
  const id = `bars-${title.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <section aria-labelledby={id} className={styles.section}>
      <h2 id={id} className={styles.title}>
        {title}
      </h2>
      <ol className={styles.list}>
        {items.map((i) => (
          <li key={i.key} className={styles.item}>
            <span className={styles.name}>
              {i.name}
              {i.note ? <span className={styles.note}> {i.note}</span> : null}
            </span>
            <span className={styles.value}>{i.valueText}</span>
            <span className={styles.track} aria-hidden="true">
              <span className={styles.bar} style={{ width: `${max > 0 ? Math.max((i.value / max) * 100, 1) : 0}%` }} />
            </span>
            <span className={styles.detail}>{i.detail}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
