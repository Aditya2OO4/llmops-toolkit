import { useId, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { serverUrl } from "../api/client";
import { ApiError } from "../api/models";
import { CodeSnippet } from "../components/CodeSnippet/CodeSnippet";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { en } from "../copy/en";
import { openPage } from "../lib/nav";
import styles from "./Login.module.css";

/** Only a path on this server: never another site (`//evil.example`, `https://...`). */
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return "/";
  return next;
}

/** "What is the password for this server?" - shown when the server has one (`llmops password`). */
export function Login() {
  const id = useId();
  const [params] = useSearchParams();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const t = en.login;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      await api.login(password);
      // A full page load: every screen starts fresh with the new session, and the trace page
      // or the API docs (served by the server, not this app) open as well.
      openPage(safeNext(params.get("next")));
    } catch (err) {
      setBusy(false);
      const e2 = err instanceof ApiError ? err : new ApiError("network", "unreachable");
      if (e2.status === 429) setProblem(t.wait);
      else if (e2.status === 401) setProblem(t.wrong);
      else if (e2.kind === "network") setProblem(en.states.unreachable(serverUrl()));
      else setProblem(en.states.failed(e2.message));
    }
  }

  return (
    <main id="main" className={styles.page}>
      <div className={styles.card}>
        <ScreenTitle question={t.question} />
        <p className={styles.detail}>{t.answer}</p>
        <form className={styles.form} onSubmit={submit}>
          <label htmlFor={`${id}-password`} className={styles.label}>
            {t.password}
          </label>
          <input
            id={`${id}-password`}
            type="password"
            autoComplete="current-password"
            required
            value={password}
            aria-invalid={problem ? true : undefined}
            aria-describedby={problem ? `${id}-problem` : undefined}
            onChange={(e) => setPassword(e.target.value)}
          />
          {problem ? (
            <p id={`${id}-problem`} className={styles.problem} role="alert">
              {problem}
            </p>
          ) : null}
          <button type="submit" className={styles.submit} disabled={busy || !password}>
            {busy ? t.busy : t.submit}
          </button>
        </form>
        <p className={styles.help}>{t.forgot}</p>
        <CodeSnippet code={t.command} label={t.commandLabel} />
      </div>
    </main>
  );
}
