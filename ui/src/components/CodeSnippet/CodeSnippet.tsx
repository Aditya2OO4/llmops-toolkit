import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";
import { en } from "../../copy/en";
import styles from "./CodeSnippet.module.css";

type CopyState = "idle" | "copied" | "failed";

/** Code the person copies into a terminal or their app, with a Copy button (DESIGN_SYSTEM Section 5). */
export function CodeSnippet({ code, label }: { code: string; label: string }) {
  // The state belongs to the code it was set for: new code shows a fresh Copy button.
  const [result, setResult] = useState<{ code: string; state: CopyState }>({ code, state: "idle" });
  const state = result.code === code ? result.state : "idle";

  useEffect(() => {
    if (state !== "copied") return;
    const timer = window.setTimeout(() => setResult({ code, state: "idle" }), 2000);
    return () => window.clearTimeout(timer);
  }, [state, code]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setResult({ code, state: "copied" });
    } catch {
      setResult({ code, state: "failed" });
    }
  }

  return (
    <div className={styles.snippet}>
      <pre className={styles.code} tabIndex={0} aria-label={label}>
        <code>{code}</code>
      </pre>
      <button type="button" className={styles.button} onClick={() => void copy()} aria-label={en.setup.copyLabel(label)}>
        {state === "copied" ? (
          <Check aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
        ) : (
          <Copy aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
        )}
        <span aria-hidden="true">{state === "copied" ? en.setup.copied : en.setup.copy}</span>
      </button>
      <p className="visually-hidden" role="status">
        {state === "copied" ? en.setup.copied : ""}
      </p>
      {state === "failed" ? (
        <p className={styles.failed} role="alert">
          {en.setup.copyFailed}
        </p>
      ) : null}
    </div>
  );
}
