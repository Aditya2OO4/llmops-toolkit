import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useLocation, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "../routes";

vi.mock("../api", async () => {
  const { mockApi } = await import("../api/mockClient");
  return { api: mockApi, isMock: false };
});

const where = { path: "" };
function Routes() {
  const loc = useLocation();
  where.path = loc.pathname + loc.search;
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

const bodyRows = () => screen.getAllByRole("row").slice(1);

describe("Requests screen", () => {
  it("opens on Failed with an answer, a table and links to each story", async () => {
    renderAt("/apps/job-hunter/requests", "degraded");
    expect(await screen.findByText("6 requests failed in the last 24 hours.")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Failed" })).toHaveAttribute("aria-selected", "true");
    expect(bodyRows()).toHaveLength(6);
    const first = within(bodyRows()[0]!);
    expect(first.getByText("Failed (500)")).toBeInTheDocument();
    expect(first.getByText("No AI")).toBeInTheDocument();
    expect(first.getByRole("link", { name: "POST /apply" }).getAttribute("href")).toMatch(/^\/requests\/[0-9a-f]{32}$/);
  });

  it("keeps a route filter from the evidence link and can drop it", async () => {
    renderAt("/apps/job-hunter/requests?tab=slowest&route=%2Fsearch", "degraded");
    expect(await screen.findByText(/^The slowest request to \/search in the last 24 hours took \d+(\.\d)? s\.$/)).toBeInTheDocument();
    expect(screen.getByText("Showing requests to /search only.")).toBeInTheDocument();
    expect(bodyRows()).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "Show all requests" }));
    expect(await screen.findByText(/^The slowest request in the last 24 hours took/)).toBeInTheDocument();
    expect(where.path).toBe("/apps/job-hunter/requests?tab=slowest");
  });

  it("no failures is an invitation, not a dead end", async () => {
    renderAt("/apps/job-hunter/requests", "healthy");
    expect((await screen.findAllByText("No failed requests in the last 24 hours."))[0]).toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: "See recent requests" }));
    expect(await screen.findByText("21 requests in the last 24 hours.")).toBeInTheDocument();
  });
});
