import { EmptyState } from "../components/States/States";
import { ScreenTitle } from "../components/ScreenTitle/ScreenTitle";
import { en } from "../copy/en";

export function NotFound() {
  return (
    <>
      <ScreenTitle question={en.states.notFound} />
      <EmptyState body={en.states.notFoundBody} action={{ label: en.states.notFoundAction, to: "/" }} />
    </>
  );
}
