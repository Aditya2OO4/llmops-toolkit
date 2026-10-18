import { useParams } from "react-router-dom";
import { EmptyState } from "../components/States/States";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { en } from "../copy/en";
import { useViewQuery } from "../lib/url";

type Screen = keyof typeof en.questions;

/** Placeholder for screens built in later phases: the question, and a next step (no dead end). */
export function Building({ screen }: { screen: Screen }) {
  const { app } = useParams();
  const { keep } = useViewQuery();
  if (screen === "setup") {
    // On a fresh install "/" leads here, so a link back to the overview would loop (P8).
    return (
      <>
        <ScreenTitle question={en.questions.setup} />
        <EmptyState body={en.building.setupBody} />
      </>
    );
  }
  const to = app ? `/apps/${encodeURIComponent(app)}${keep()}` : "/";
  return (
    <>
      <ScreenTitle question={en.questions[screen]} />
      <EmptyState body={en.building.body} action={{ label: en.building.action, to }} />
    </>
  );
}
