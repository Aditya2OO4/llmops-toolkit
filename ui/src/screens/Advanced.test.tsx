import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { advancedInfo } from "../mocks/scenarios/lib";
import { routes } from "../routes";
import { advancedAnswer } from "./Advanced";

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

describe("Advanced wording", () => {
  it("is calm when the optional tools are simply not started", () => {
    expect(advancedAnswer(advancedInfo("advanced"))).toBe("Everything llmops needs is working.");
    expect(advancedAnswer(advancedInfo("core"))).toMatch(/^Grafana, Prometheus and Loki are not running\. They are optional/);
    expect(advancedAnswer(advancedInfo("advanced", true))).toBe("Loki (logs for Grafana) is not working.");
    const noDb = advancedInfo("core");
    noDb.components[0] = { name: "database", state: "down", optional: false, detail: "OperationalError" };
    expect(advancedAnswer(noDb)).toBe("Database (PostgreSQL) is not working.");
  });
});

describe("Advanced screen", () => {
  it("core stack: parts, how to start the optional tools, no Grafana link", async () => {
    renderAt("/advanced", "cost-spike");
    expect(await screen.findByText(/They are optional/)).toBeInTheDocument();
    const loki = document.querySelector('[data-part="loki"]') as HTMLElement;
    expect(within(loki).getByText("Not running")).toBeInTheDocument();
    expect(screen.getByText("Start them with: llmops up --advanced")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Grafana dashboards/ })).toBeNull();
    expect(screen.getByRole("link", { name: /Raw metrics/ })).toHaveAttribute("href", "http://localhost:8765/metrics");
    expect(screen.getByText("0.1.0")).toBeInTheDocument();
  });

  it("advanced stack: Grafana link; a broken tool says why", async () => {
    renderAt("/advanced", "degraded");
    expect(await screen.findByText("Loki (logs for Grafana) is not working.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Grafana dashboards/ })).toHaveAttribute("href", "http://127.0.0.1:3000");
    expect(screen.getByText("Reason: HTTP 503")).toBeInTheDocument();
  });
});

describe("keyboard shortcuts", () => {
  it("g then q opens Quality of the current app; typing in a field never does", async () => {
    renderAt("/apps/job-hunter", "healthy");
    await screen.findByRole("heading", { name: "Is my app OK right now?" });
    fireEvent.keyDown(screen.getByLabelText("App"), { key: "g" });
    fireEvent.keyDown(screen.getByLabelText("App"), { key: "q" });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Is my app OK right now?");
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "q" });
    expect(await screen.findByRole("heading", { name: "Did my last change make answers better or worse?" })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "o" });
    expect(await screen.findByRole("heading", { name: "Is my app OK right now?" })).toBeInTheDocument();
  });
});
