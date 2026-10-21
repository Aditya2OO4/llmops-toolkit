import { Info, OctagonX } from "lucide-react";
import { Link } from "react-router-dom";
import { ApiError } from "../../api/models";
import { serverUrl } from "../../api/client";
import { en } from "../../copy/en";
import styles from "./States.module.css";

/** Empty states are invitations: what is true, and the next step (P8). A web address opens the docs in a new tab. */
export function EmptyState({ body, action }: { body: string; action?: { label: string; to: string } }) {
  return (
    <div className={styles.state}>
      <Info aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
      <div className={styles.text}>
        <p>{body}</p>
        {action && /^https?:/.test(action.to) ? (
          <a className={styles.button} href={action.to} target="_blank" rel="noreferrer">
            {action.label}
          </a>
        ) : action ? (
          <Link className={styles.button} to={action.to}>
            {action.label}
          </Link>
        ) : null}
      </div>
    </div>
  );
}

/** Errors say what happened and what to do, without apologies (PRODUCT_UX Section 7). */
export function ErrorState({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const message =
    error instanceof ApiError && error.kind === "http"
      ? en.states.failed(error.message)
      : en.states.unreachable(serverUrl());
  return (
    <div className={`${styles.state} ${styles.error}`} role="alert">
      <OctagonX aria-hidden="true" className={styles.icon} strokeWidth={1.75} />
      <div className={styles.text}>
        <p>{message}</p>
        <button type="button" className={styles.button} onClick={onRetry}>
          {en.states.retry}
        </button>
      </div>
    </div>
  );
}
