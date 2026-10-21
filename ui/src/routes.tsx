import type { RouteObject } from "react-router-dom";
import { AppShell } from "./components/AppShell/AppShell";
import { AiUsage } from "./screens/AiUsage";
import { Attention } from "./screens/Attention";
import { Building } from "./screens/Building";
import { NotFound } from "./screens/NotFound";
import { Overview } from "./screens/Overview";
import { Quality } from "./screens/Quality";
import { Requests } from "./screens/Requests";
import { RequestStory } from "./screens/RequestStory";
import { RootRedirect } from "./screens/RootRedirect";
import { Setup } from "./screens/Setup";

// URLs from docs/UI_ARCHITECTURE.md Section 5. Screens not built yet show their question and a way back.
export const routes: RouteObject[] = [
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <RootRedirect /> },
      { path: "apps/:app", element: <Overview /> },
      { path: "apps/:app/attention", element: <Attention /> },
      { path: "apps/:app/requests", element: <Requests /> },
      { path: "apps/:app/ai", element: <AiUsage /> },
      { path: "apps/:app/quality", element: <Quality /> },
      { path: "requests/:traceId", element: <RequestStory /> },
      { path: "setup", element: <Setup /> },
      { path: "advanced", element: <Building screen="advanced" /> },
      { path: "*", element: <NotFound /> },
    ],
  },
];
