import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setup } from "../mocks/scenarios/lib";
import { routes } from "../routes";
import { setupPhase } from "./Setup";

vi.mock("../api", async () => {
  const { mockApi } = await import("../api/mockClient");
  return { api: mockApi, isMock: false };
});

const location = { pathname: "" };
function Routes() {
  location.pathname = useLocation().pathname;
  return useRoutes(routes);
}

function renderAt(path: string, scenario: string) {
  window.history.replaceState(null, "", `/?scenario=${scenario}`);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Routes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => sessionStorage.clear());

describe("setupPhase", () => {
  it("is connected as soon as one event has arrived, waiting before, late after a minute", () => {
    expect(setupPhase(setup(0, [], 0), false)).toBe("waiting");
    expect(setupPhase(setup(0, [], 0), true)).toBe("late");
    expect(setupPhase(setup(0, ["my-app"], 1), true)).toBe("connected");
  });
});

describe("Setup screen", () => {
  it("waits for the first request on a fresh install, with the key filled in", async () => {
    renderAt("/setup", "empty");
    expect(await screen.findByText("Not yet. Follow the three steps below.")).toBeInTheDocument();
    expect(screen.getByText("Waiting for your first request...")).toBeInTheDocument();
    expect(screen.getByLabelText("Add these lines where your app starts")).toHaveTextContent(
      'api_key="dev-demo-key-not-real-me"',
    );
    expect(screen.queryByRole("link", { name: "Open overview" })).not.toBeInTheDocument();
  });

  it("says connected and offers the overview once data arrives", async () => {
    renderAt("/setup", "healthy");
    expect(await screen.findByText("Yes, your apps are connected.")).toBeInTheDocument();
    expect(screen.getByText("We are receiving data from job-hunter and research-agent.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open overview" })).toHaveAttribute("href", "/apps/job-hunter");
    expect(screen.getByRole("heading", { name: "Connect another app" })).toBeInTheDocument();
  });

  it("sends the overview of an app to setup while nothing has arrived", async () => {
    renderAt("/apps/my-app", "empty");
    expect(await screen.findByText("Not yet. Follow the three steps below.")).toBeInTheDocument();
    expect(location.pathname).toBe("/setup");
  });
});
