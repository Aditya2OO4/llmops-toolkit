import { lazy, Suspense } from "react";
import type { RouteObject } from "react-router-dom";
import { AppShell } from "./components/AppShell/AppShell";
import { VerdictSkeleton } from "./components/Verdict/Verdict";
import { NotFound } from "./screens/NotFound";
import { Overview } from "./screens/Overview";
import { RootRedirect } from "./screens/RootRedirect";

/** Every screen but Overview (the landing page) loads its code when it is first opened. */
function screen(load: Parameters<typeof lazy>[0]) {
  const Screen = lazy(load);
  return (
    <Suspense
      fallback={
        <div aria-busy="true">
          <VerdictSkeleton />
        </div>
      }
    >
      <Screen />
    </Suspense>
  );
}

const Attention = () => import("./screens/Attention").then((m) => ({ default: m.Attention }));
const Requests = () => import("./screens/Requests").then((m) => ({ default: m.Requests }));
const AppMap = () => import("./screens/AppMap").then((m) => ({ default: m.AppMap }));
const AiUsage = () => import("./screens/AiUsage").then((m) => ({ default: m.AiUsage }));
const Quality = () => import("./screens/Quality").then((m) => ({ default: m.Quality }));
const RequestStory = () => import("./screens/RequestStory").then((m) => ({ default: m.RequestStory }));
const Alerts = () => import("./screens/Alerts").then((m) => ({ default: m.Alerts }));
const Setup = () => import("./screens/Setup").then((m) => ({ default: m.Setup }));
const Advanced = () => import("./screens/Advanced").then((m) => ({ default: m.Advanced }));
const Login = () => import("./screens/Login").then((m) => ({ default: m.Login }));

// URLs from docs/UI_ARCHITECTURE.md Section 5.
export const routes: RouteObject[] = [
  { path: "/login", element: screen(Login) }, // outside the shell: nothing to navigate to yet
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <RootRedirect /> },
      { path: "apps/:app", element: <Overview /> },
      { path: "apps/:app/attention", element: screen(Attention) },
      { path: "apps/:app/requests", element: screen(Requests) },
      { path: "apps/:app/map", element: screen(AppMap) },
      { path: "apps/:app/ai", element: screen(AiUsage) },
      { path: "apps/:app/quality", element: screen(Quality) },
      { path: "apps/:app/alerts", element: screen(Alerts) },
      { path: "requests/:traceId", element: screen(RequestStory) },
      { path: "setup", element: screen(Setup) },
      { path: "advanced", element: screen(Advanced) },
      { path: "*", element: <NotFound /> },
    ],
  },
];
