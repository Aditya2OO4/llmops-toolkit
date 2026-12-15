import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { useEffect } from "react";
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
  const { pathname } = useLocation();
  useEffect(() => {
    location.pathname = pathname;
  });
  return useRoutes(routes);
}

function renderAt(path: string, scenario: string) {
  window.history.replaceState(null, "", `/?scenario=${scenario}`);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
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

describe("Setup: key held back from other computers (review-1 F-006)", () => {
  afterEach(() => vi.restoreAllMocks());

  it("says where to find the key instead of claiming the server has none", async () => {
    const { mockApi } = await import("../api/mockClient");
    vi.spyOn(mockApi, "setupStatus").mockResolvedValue({ ...setup(0, [], 0), api_key: null });
    renderAt("/setup", "empty");
    expect(await screen.findByText(/only shown on the computer the server runs on/)).toBeInTheDocument();
    expect(screen.getByText(/dev-\.\.\.me/)).toBeInTheDocument();
    expect(screen.queryByText(/This server has no API key set/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Add these lines where your app starts")).not.toHaveTextContent("api_key=");
  });

  it("still warns when the server really has no key", async () => {
    const { mockApi } = await import("../api/mockClient");
    const none = { ...setup(0, [], 0), api_key: null, api_key_hint: null };
    vi.spyOn(mockApi, "setupStatus").mockResolvedValue(none);
    renderAt("/setup", "empty");
    expect(await screen.findByText(/This server has no API key set/)).toBeInTheDocument();
  });
});

describe("Setup: optional click tracking", () => {
  it("offers the script with what it does and does not collect, after the three steps", async () => {
    renderAt("/setup", "empty");
    expect(await screen.findByRole("heading", { level: 2, name: "Also watch how visitors click (optional)" })).toBeInTheDocument();
    expect(screen.getByText(/never sends: what anyone types/)).toBeInTheDocument();
    expect(screen.getByText(/Do Not Track/)).toBeInTheDocument();
    const code = document.querySelector('[aria-label="Click tracking script"], pre, code');
    expect(document.body.textContent).toContain('<script src="http://localhost:8765/guard.js"');
    expect(document.body.textContent).toContain('data-key="demo0beacon0key0notreal"');
    expect(code).not.toBeNull();
    expect(screen.getByText("Not receiving click timing yet. Open a page that has the line above.")).toBeInTheDocument();
  });

  it("says what the script keeps in the browser and how to hide private page names", async () => {
    renderAt("/setup", "empty");
    expect(await screen.findByText(/session storage/)).toBeInTheDocument();
    expect(screen.getByText(/data-pages/)).toHaveTextContent("data-page=");
  });

  it("tells people behind a proxy or several workers what to set", async () => {
    renderAt("/setup", "empty");
    expect(await screen.findByText(/behind a load balancer or proxy/)).toHaveTextContent("--proxy-headers");
    expect(screen.getByText(/behind a load balancer or proxy/)).toHaveTextContent("LLMOPS_GUARD_SALT");
  });
});

