import { Navigate, useParams } from "react-router-dom";
import { useApps, useInsights, useSummary, waiting } from "../api/hooks";
import type { Summary } from "../api/models";
import { AttentionList } from "../components/AttentionList/AttentionList";
import { ChangeList } from "../components/ChangeList/ChangeList";
import { Pulse, PulseSkeleton } from "../components/Pulse/Pulse";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { ErrorState } from "../components/States/States";
import { Verdict, VerdictSkeleton } from "../components/Verdict/Verdict";
import { VitalsRow, VitalsSkeleton } from "../components/Vitals/Vitals";
import { en } from "../copy/en";
import { useViewQuery } from "../lib/url";
import styles from "./Overview.module.css";

/** "Is my app OK right now?" - verdict, Pulse, four vitals, what needs attention, recent changes. */
export function Overview() {
  const { app } = useParams();
  const { env, range, keep } = useViewQuery();
  const summary = useSummary(app, env, range);
  const open = useInsights(app, env, "open");
  const total = waiting(open.data?.items).length;
  const apps = useApps();
  // Nothing has ever arrived: the first-run guide is the only useful page (PRODUCT_UX Section 6).
  // Only a fresh answer counts: a list cached from before the first event would bounce back to Setup.
  if (apps.data && apps.data.items.length === 0 && !apps.isFetching) return <Navigate replace to="/setup" />;
  return (
    <>
      <ScreenTitle question={en.questions.overview} />
      <div className={styles.overview} data-stagger aria-busy={summary.isPending}>
        {summary.isPending ? (
          <>
            <div className={styles.hero} data-level="no_data" aria-hidden="true">
              <VerdictSkeleton />
              <PulseSkeleton />
            </div>
            <VitalsSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : summary.isError ? (
          <ErrorState error={summary.error} onRetry={() => void summary.refetch()} />
        ) : (
          <Answer summary={summary.data} total={total} keep={keep()} />
        )}
      </div>
    </>
  );
}

function Answer({ summary, total, keep }: { summary: Summary; total: number; keep: string }) {
  return (
    <>
      <section className={styles.hero} data-level={summary.verdict.level}>
        <div aria-live="polite">
          <Verdict summary={summary} total={total} />
        </div>
        {summary.verdict.level === "no_data" ? null : <Pulse pulse={summary.pulse} />}
      </section>
      {summary.verdict.level === "no_data" ? null : (
        <>
          <VitalsRow vitals={summary.vitals} range={summary.range} qualityTo={`/apps/${encodeURIComponent(summary.app)}/quality${keep}`} />
          {/* "Nothing needs your attention" would contradict a quiet or failing verdict */}
          {summary.insights.length || summary.verdict.level === "ok" ? (
            <AttentionList app={summary.app} insights={summary.insights} total={total} keep={keep} />
          ) : null}
          <ChangeList summary={summary} />
        </>
      )}
    </>
  );
}
