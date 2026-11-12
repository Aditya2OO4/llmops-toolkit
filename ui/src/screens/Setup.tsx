import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useSetupStatus } from "../api/hooks";
import type { SetupStatus } from "../api/models";
import { CodeSnippet } from "../components/CodeSnippet/CodeSnippet";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { ErrorState } from "../components/States/States";
import { StatusBadge } from "../components/StatusBadge/StatusBadge";
import { Tabs } from "../components/Tabs/Tabs";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { beaconSnippet, DOCTOR, FRAMEWORKS, INSTALL, snippet, type Framework } from "../lib/snippets";
import styles from "./Setup.module.css";

export const LATE_AFTER_MS = 60_000; // show the checks after a minute without data (PRODUCT_UX Section 6)

export type SetupPhase = "waiting" | "late" | "connected";

export function setupPhase(status: SetupStatus, late: boolean): SetupPhase {
  if (status.events_total > 0) return "connected";
  return late ? "late" : "waiting";
}

/** "Is my app connected?" - three steps, then live detection of the first event (P9). */
export function Setup() {
  const status = useSetupStatus();
  const [late, setLate] = useState(false);
  const connected = (status.data?.events_total ?? 0) > 0;

  const queryClient = useQueryClient();

  useEffect(() => {
    if (connected) {
      void queryClient.invalidateQueries({ queryKey: ["apps"] }); // the app list and switcher pick up the new app now
      return;
    }
    const timer = window.setTimeout(() => setLate(true), LATE_AFTER_MS);
    return () => window.clearTimeout(timer);
  }, [connected, queryClient]);

  return (
    <>
      <ScreenTitle question={en.questions.setup} />
      {status.isPending ? (
        <div aria-busy="true">
          <VerdictSkeleton />
          <span className="visually-hidden">{en.states.loading}</span>
        </div>
      ) : status.isError ? (
        <ErrorState error={status.error} onRetry={() => void status.refetch()} />
      ) : (
        <SetupBody status={status.data} phase={setupPhase(status.data, late)} />
      )}
    </>
  );
}

function SetupBody({ status, phase }: { status: SetupStatus; phase: SetupPhase }) {
  const [framework, setFramework] = useState<Framework>("fastapi");
  const t = en.setup;
  const first = status.apps_seen[0];
  return (
    <div className={styles.setup}>
      <div className={styles.answer} aria-live="polite" data-phase={phase}>
        {phase === "connected" ? (
          <>
            <StatusBadge level="ok" word={t.badge.connected} />
            <p className={styles.headline}>{t.answer.connected(status.apps_seen.length)}</p>
            <p className={styles.detail}>{t.answer.connectedDetail(status.apps_seen)}</p>
            <Link className={styles.primary} to={first ? `/apps/${encodeURIComponent(first)}` : "/"}>
              {t.answer.open}
            </Link>
          </>
        ) : (
          <>
            <StatusBadge level={phase === "late" ? "attention" : "no_data"} word={t.badge[phase]} />
            <p className={styles.headline}>{phase === "late" ? t.answer.late : t.answer.waiting}</p>
            <p className={styles.detail}>{phase === "late" ? t.answer.lateDetail : t.answer.waitingDetail}</p>
          </>
        )}
      </div>

      <section aria-labelledby="setup-steps">
        <h2 id="setup-steps" className={styles.section}>
          {phase === "connected" ? t.stepsAgain : t.steps}
        </h2>
        <ol className={styles.steps}>
          <li className={styles.step}>
            <h3 className={styles.stepTitle}>{t.install.title}</h3>
            <p>{t.install.body}</p>
            <CodeSnippet code={INSTALL} label={t.install.title} />
          </li>
          <li className={styles.step}>
            <h3 className={styles.stepTitle}>{t.add.title}</h3>
            <p>{t.add.body}</p>
            {status.api_key ? null : status.api_key_hint ? (
              <p className={styles.note} role="note">
                {t.add.keyHidden(status.api_key_hint)}
              </p>
            ) : (
              <p className={styles.warning} role="note">
                {t.add.noKey}
              </p>
            )}
            <Tabs label={t.add.tabs} keys={FRAMEWORKS} names={t.add.frameworks} selected={framework} onSelect={setFramework}>
              <CodeSnippet code={snippet(framework, status.server_url, status.api_key)} label={t.add.title} />
            </Tabs>
            {status.api_key ? <p className={styles.note}>{t.add.keyNote}</p> : null}
          </li>
          <li className={styles.step}>
            <h3 className={styles.stepTitle}>{t.wait.title}</h3>
            <p>{t.wait.body}</p>
            {phase === "connected" ? null : (
              <p className={styles.live}>
                <span className={styles.dot} aria-hidden="true" />
                {t.wait.waiting}
              </p>
            )}
            {phase === "late" ? <Checks status={status} /> : null}
          </li>
        </ol>
      </section>
      {status.beacon_key ? <ClickTracking status={status} key={status.beacon_key} /> : null}
    </div>
  );
}

/** Optional step 4: the click-timing script, with a plain statement of what it does and does not collect. */
function ClickTracking({ status }: { status: SetupStatus }) {
  const g = en.setup.guard;
  return (
    <section aria-labelledby="setup-guard">
      <h2 id="setup-guard" className={styles.section}>
        {g.title}
      </h2>
      <div className={`${styles.step} ${styles.fourth}`}>
        <p>{g.body}</p>
        <CodeSnippet code={beaconSnippet(status.server_url, status.beacon_key ?? "")} label={g.snippet} />
        <p>{g.collected}</p>
        <p>{g.notCollected}</p>
        <p>{g.storage}</p>
        <p className={styles.note}>{g.pagesHint}</p>
        <p className={styles.note}>{g.consent}</p>
        <p className={styles.note}>{g.behindProxy}</p>
        <p className={styles.live} aria-live="polite">
          {status.interactions_total > 0 ? g.on(status.interactions_total) : g.off}
        </p>
        <p className={styles.note}>{g.rules}</p>
      </div>
    </section>
  );
}

function Checks({ status }: { status: SetupStatus }) {
  const h = en.setup.help;
  return (
    <div className={styles.checks}>
      <h4 className={styles.checksTitle}>{h.title}</h4>
      <ul className={styles.checkList}>
        <li>{h.reach(status.server_url)}</li>
        {status.api_key_hint ? <li>{h.key(status.api_key_hint)}</li> : null}
        <li>{h.used}</li>
      </ul>
      <p>{h.doctor}</p>
      <CodeSnippet code={DOCTOR} label={h.title} />
    </div>
  );
}
