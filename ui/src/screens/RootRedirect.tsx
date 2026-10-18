import { Navigate } from "react-router-dom";
import { useApps } from "../api/hooks";
import { ErrorState } from "../components/States/States";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { VerdictSkeleton } from "../components/Verdict/Verdict";
import { en } from "../copy/en";

/** `/` opens the most recently active app, or Setup when nothing has arrived yet. */
export function RootRedirect() {
  const apps = useApps();
  if (apps.isPending) {
    return (
      <>
        <ScreenTitle question={en.questions.overview} />
        <div aria-busy="true">
          <VerdictSkeleton />
          <span className="visually-hidden">{en.states.loading}</span>
        </div>
      </>
    );
  }
  if (apps.isError) {
    return (
      <>
        <ScreenTitle question={en.questions.overview} />
        <ErrorState error={apps.error} onRetry={() => void apps.refetch()} />
      </>
    );
  }
  const first = apps.data.items[0];
  return <Navigate replace to={first ? `/apps/${encodeURIComponent(first.app)}` : "/setup"} />;
}
