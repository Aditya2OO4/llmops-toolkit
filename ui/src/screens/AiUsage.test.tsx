import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { markerLabel } from "../components/CostChart/CostChart";
import { routes } from "../routes";
import { spendText } from "./AiUsage";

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

const usage = (cost: number, usual: number | null) =>
  ({
    spend: { cost_usd: cost, usual_cost_usd: usual, calls: 1180, per_request_usd: 0.0041 },
  }) as Parameters<typeof spendText>[0];

describe("AI usage wording", () => {
  it("always compares with the usual, in words", () => {
    expect(spendText(usage(3.38, 1.4), "the last 24 hours")).toEqual([
      "You spent $3.38 on AI in the last 24 hours.",
      "That is 2.4 times the usual $1.40.",
      "1,180 AI calls, about $0.0041 per request.",
    ]);
    expect(spendText(usage(1.42, 1.3), "x")[1]).toBe("About the same as usual ($1.30).");
    expect(spendText(usage(0.5, 1.3), "x")[1]).toBe("That is less than the usual $1.30.");
    expect(spendText(usage(1.42, 1.1), "x")[1]).toBe("A bit more than the usual $1.10.");
    expect(spendText(usage(0.5, null), "x")[1]).toBe("Needs more traffic to compare with usual.");
  });

  it("labels prompt-version markers briefly", () => {
    expect(markerLabel("Prompt version v4 started being used")).toBe("v4 started");
    expect(markerLabel("Something else")).toBe("Something else");
  });
});

describe("AI usage screen", () => {
  it("answers first, then the chart, both bar lists and the expensive requests", async () => {
    renderAt("/apps/job-hunter/ai", "cost-spike");
    expect(await screen.findByText("You spent $3.38 on AI in the last 24 hours.")).toBeInTheDocument();
    expect(screen.getByText("That is 2.4 times the usual $1.40.")).toBeInTheDocument();
    expect(await screen.findByText(/^AI spend per 30 minutes\. \$3\.38 in total; the most was/)).toBeInTheDocument();
    const models = screen.getByRole("region", { name: "By model" });
    expect(within(models).getAllByRole("listitem")[0]).toHaveTextContent("llama-3.3-70b");
    expect(within(models).getAllByRole("listitem")[0]).toHaveTextContent("$3.14");
    expect(within(screen.getByRole("region", { name: "By prompt version" })).getAllByRole("listitem")).toHaveLength(2);
    const expensive = within(screen.getByRole("region", { name: "Most expensive requests" }));
    expect(expensive.getAllByRole("link")[0]?.getAttribute("href")).toMatch(/^\/requests\/[0-9a-f]{32}$/);
    fireEvent.click(screen.getByText("See the numbers"));
    expect(screen.getAllByRole("row").length).toBeGreaterThan(48);
  });

  it("a new app without prompt versions says so plainly", async () => {
    renderAt("/apps/research-agent/ai", "healthy");
    expect(await screen.findByText("Needs more traffic to compare with usual.")).toBeInTheDocument();
    expect(screen.getByText("No prompt version")).toBeInTheDocument();
  });

  it("an app without AI calls gets an explanation, not empty charts", async () => {
    renderAt("/apps/nobody/ai", "healthy");
    expect(await screen.findByText("No AI calls in the last 24 hours.")).toBeInTheDocument();
    expect(screen.getByText(/lo\.track_llm/)).toBeInTheDocument();
  });
});
