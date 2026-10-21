import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "../routes";

vi.mock("../api", async () => {
  const { mockApi } = await import("../api/mockClient");
  return { api: mockApi, isMock: false };
});

// The app uses a data router; tests use the same route table in a MemoryRouter
// (jsdom's AbortSignal does not satisfy the data router's fetch Request in Node).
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
  return { state: { location } };
}

afterEach(() => sessionStorage.clear());

describe("app shell", () => {
  it("opens the most recently active app from /", async () => {
    const router = renderAt("/", "healthy");
    expect(await screen.findByText("Everything looks healthy.")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/apps/job-hunter");
    expect(screen.getByRole("heading", { level: 1, name: "Is my app OK right now?" })).toBeInTheDocument();
  });

  it("sends a fresh install to setup", async () => {
    const router = renderAt("/", "empty");
    expect(await screen.findByRole("heading", { name: "Is my app connected?" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/setup");
  });

  it("says what to do when the server cannot be reached", async () => {
    renderAt("/apps/job-hunter", "error");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Can't reach the llmops server at");
    expect(alert).toHaveTextContent("llmops doctor");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("shows the attention count next to the navigation item", async () => {
    renderAt("/apps/job-hunter", "degraded");
    expect(await screen.findAllByText("2 items need your attention")).not.toHaveLength(0);
  });

  it("never dead-ends on a screen that is still being built", async () => {
    renderAt("/apps/job-hunter/quality", "healthy");
    expect(await screen.findByRole("heading", { name: "Did my last change make answers better or worse?" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open overview" })).toHaveAttribute("href", "/apps/job-hunter");
  });

  it("uses the word App, never service", async () => {
    renderAt("/apps/job-hunter", "healthy");
    expect(await screen.findAllByText("App")).not.toHaveLength(0);
    expect(document.body.textContent).not.toMatch(/\bservice\b/i);
  });
});
