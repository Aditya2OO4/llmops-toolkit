import { useEffect } from "react";
import { en } from "../../copy/en";
import styles from "./ScreenTitle.module.css";

/** The screen title IS the question (P2). Focus lands here after navigation. */
export function ScreenTitle({ question }: { question: string }) {
  useEffect(() => {
    document.title = `${question} - ${en.product}`;
  }, [question]);
  return (
    <h1 id="main-heading" tabIndex={-1} className={styles.title}>
      {question}
    </h1>
  );
}
