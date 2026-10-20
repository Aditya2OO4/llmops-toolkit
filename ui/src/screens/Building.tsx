import { useParams } from "react-router-dom";
import { EmptyState } from "../components/States/States";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { en } from "../copy/en";
import { useViewQuery } from "../lib/url";

type Screen = Exclude<keyof typeof en.questions, "overview" | "setup">;

/** Placeholder for screens built in later phases: the question, and a next step (no dead end). */
export function Building({ screen }: { screen: Screen }) {
  const { app } = useParams();
  const { keep } = useViewQuery();
  const to = app ? `/apps/${encodeURIComponent(app)}${keep()}` : "/";
  return (
    <>
      <ScreenTitle question={en.questions[screen]} />
      <EmptyState body={en.building.body} action={{ label: en.building.action, to }} />
    </>
  );
}
