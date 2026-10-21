import { useEffect, useRef } from "react";
import { en } from "../../copy/en";
import styles from "./ScreenTitle.module.css";

let focusPending = false;

/** After navigation, focus the screen title. A lazily loaded screen has no title yet: it then
 * takes the focus itself as soon as it appears. */
export function focusScreenTitle(): void {
  const heading = document.getElementById("main-heading");
  focusPending = !heading;
  heading?.focus();
}

/** The screen title IS the question (P2). Focus lands here after navigation. */
export function ScreenTitle({ question }: { question: string }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    document.title = `${question} - ${en.product}`;
  }, [question]);
  useEffect(() => {
    if (focusPending) {
      focusPending = false;
      ref.current?.focus();
    }
  }, []);
  return (
    <h1 id="main-heading" ref={ref} tabIndex={-1} className={styles.title}>
      {question}
    </h1>
  );
}
