import { Navigate, useParams } from "react-router-dom";
import { useApps, useSummary } from "../api/hooks";
import { ErrorState } from "../components/States/States";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { Verdict, VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";
import { useViewQuery } from "../lib/url";

// U0: the answer sentence only. Pulse, vitals, attention list and changes arrive in U2.
export function Overview() {
  const { app } = useParams();
  const { env, range } = useViewQuery();
  const summary = useSummary(app, env, range);
  const apps = useApps();
  // Nothing has ever arrived: the first-run guide is the only useful page (PRODUCT_UX Section 6).
  // Only a fresh answer counts: a list cached from before the first event would bounce back to Setup.
  if (apps.data && apps.data.items.length === 0 && !apps.isFetching) return <Navigate replace to="/setup" />;
  return (
    <>
      <ScreenTitle question={en.questions.overview} />
      <div aria-live="polite" aria-busy={summary.isPending}>
        {summary.isPending ? (
          <>
            <VerdictSkeleton />
            <span className="visually-hidden">{en.states.loading}</span>
          </>
        ) : summary.isError ? (
          <ErrorState error={summary.error} onRetry={() => void summary.refetch()} />
        ) : (
          <Verdict summary={summary.data} />
        )}
      </div>
    </>
  );
}
