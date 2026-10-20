import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";
import styles from "./Tabs.module.css";

interface TabsProps<K extends string> {
  label: string;
  keys: K[];
  names: Record<K, string>;
  selected: K;
  onSelect: (key: K) => void;
  children: ReactNode; // the selected tab's panel
}

/** WAI-ARIA tabs: arrow keys, Home and End move between tabs; only the selected tab is in the Tab order. */
export function Tabs<K extends string>({ label, keys, names, selected, onSelect, children }: TabsProps<K>) {
  const id = useId();
  const refs = useRef<Partial<Record<K, HTMLButtonElement | null>>>({});

  function onKeyDown(event: KeyboardEvent) {
    const at = keys.indexOf(selected);
    const moves: Record<string, number> = {
      ArrowRight: (at + 1) % keys.length,
      ArrowLeft: (at - 1 + keys.length) % keys.length,
      Home: 0,
      End: keys.length - 1,
    };
    const next = moves[event.key];
    if (next === undefined) return;
    const key = keys[next];
    if (key === undefined) return;
    event.preventDefault();
    onSelect(key);
    refs.current[key]?.focus();
  }

  return (
    <div className={styles.tabs}>
      <div role="tablist" aria-label={label} className={styles.list} onKeyDown={onKeyDown}>
        {keys.map((key) => (
          <button
            key={key}
            ref={(el) => {
              refs.current[key] = el;
            }}
            type="button"
            role="tab"
            id={`${id}-${key}`}
            aria-selected={key === selected}
            aria-controls={`${id}-panel`}
            tabIndex={key === selected ? 0 : -1}
            className={styles.tab}
            onClick={() => onSelect(key)}
          >
            {names[key]}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-${selected}`}>
        {children}
      </div>
    </div>
  );
}
