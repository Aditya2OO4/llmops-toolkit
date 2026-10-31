import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "../routes";

vi.mock("../api", async () => {
  const { mockApi } = await import("../api/mockClient");
  return { api: mockApi, isMock: false };
});

function Routes() {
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

describe("Needs attention screen", () => {
  it("answers first, then lists findings most severe first", async () => {
    renderAt("/apps/job-hunter/attention", "degraded");
    expect(await screen.findByText("2 things need your attention.")).toBeInTheDocument();
    expect(screen.getByText("Start with: 12 of every 100 requests to /apply are failing")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "What should I fix first?" })).toBeInTheDocument();
    const titles = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(titles).toEqual([
      "12 of every 100 requests to /apply are failing",
      "The slowest requests to /search now take about 9.8 s, usually 2.4 s",
    ]);
    expect(screen.getByRole("tab", { name: "Open (2)" })).toHaveAttribute("aria-selected", "true");
  });

  it("snoozing moves a finding to the snoozed group and updates the answer", async () => {
    renderAt("/apps/job-hunter/attention", "quality-regression");
    const item = await screen.findByRole("article", { name: /Answers stick to the sources less/ });
    fireEvent.click(within(item).getByRole("button", { name: "Snooze for 24 hours" }));
    expect(await screen.findByText("Nothing needs your attention right now.")).toBeInTheDocument();
    expect(screen.getByText(/1 snoozed item will show again later\./)).toBeInTheDocument();
    expect(screen.getByText("Snoozed (1)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Snooze for 24 hours" })).toBeNull();
  });

  it("shows resolved findings on their own tab", async () => {
    renderAt("/apps/job-hunter/attention?tab=resolved", "healthy");
    expect(await screen.findByText("Nothing needs your attention right now.")).toBeInTheDocument();
    expect(await screen.findByText("3 of every 100 requests to /apply are failing")).toBeInTheDocument();
    expect(screen.getByText("Problems move here by themselves once they stop for 10 minutes.")).toBeInTheDocument();
  });

  it("an empty Resolved tab says so", async () => {
    renderAt("/apps/job-hunter/attention?tab=resolved", "cost-spike");
    expect(await screen.findByText("Nothing has been resolved in the last 90 days.")).toBeInTheDocument();
  });

  it("a fresh install goes to Setup", async () => {
    renderAt("/apps/job-hunter/attention", "empty");
    expect(await screen.findByRole("heading", { level: 1, name: "Is my app connected?" })).toBeInTheDocument();
  });

  it("Guard: filters to unusual visitors and Ignore this client hides that visitor's findings", async () => {
    renderAt("/apps/job-hunter/attention", "unusual-visitors");
    expect(await screen.findByText("3 things need your attention.")).toBeInTheDocument();
    const filter = screen.getByRole("button", { name: "Show only findings about unusual visitors" });
    expect(filter).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(filter);
    expect(filter).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("Ignoring only stops these notices. Nothing is ever blocked.")).toBeInTheDocument();
    const spike = screen.getByRole("article", { name: /sending many more requests than usual/ });
    expect(within(spike).queryByRole("button", { name: "Mark as expected" })).toBeNull();
    fireEvent.click(within(spike).getByRole("button", { name: "Ignore this client" }));
    expect(await screen.findByText("2 things need your attention.")).toBeInTheDocument();
    expect(screen.queryByRole("article", { name: /sending many more requests than usual/ })).toBeNull();
    const admin = screen.getByRole("article", { name: /reached \/admin\/users/ });
    expect(within(admin).getByRole("button", { name: "Mark as expected" })).toBeInTheDocument();
  });

  it("Guard: no filter and no ignore button when no finding is about a visitor", async () => {
    renderAt("/apps/job-hunter/attention", "degraded");
    expect(await screen.findByText("2 things need your attention.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /unusual visitors/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "Ignore this client" })).toBeNull();
  });
});
