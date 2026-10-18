import { useParams } from "react-router-dom";
import { useSummary } from "../api/hooks";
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
