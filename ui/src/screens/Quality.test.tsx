import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { QualityCompare } from "../api/models";
import { routes } from "../routes";
import { answerText } from "./Quality";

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

const side = (version: string, kind: "test_run" | "live_sample" = "test_run") => ({ version, run_id: "r", cases: 40, kind });
const check = (evaluator: string, label: string, a: number, b: number) => {
  const change = Math.round((b - a) * 10) / 10;
  const verdict = Math.abs(change) <= 2 ? "same" : change > 0 ? "better" : "worse";
  return { evaluator, label, a, b, change, verdict } as QualityCompare["checks"][number];
};
const cmp = (checks: QualityCompare["checks"], b = side("v4")): QualityCompare => ({ a: side("v3"), b, checks, worse_cases: [] });

describe("Quality wording", () => {
  it("names the version, the check that moved most and how much", () => {
    const c = cmp([check("faithfulness", "Sticks to the sources", 87, 75.3), check("relevance", "Answers the question", 87, 88.3)]);
    expect(answerText(c)).toEqual([
      "Prompt version v4 made answers worse than v3.",
      '"Sticks to the sources" went from 87 to 75.3 (down 11.7). The other check stayed about the same.',
      "Before: v3, test run with 40 cases. After: v4, test run with 40 cases.",
    ]);
  });

  it("says better, or about the same, in plain words", () => {
    expect(answerText(cmp([check("relevance", "Answers the question", 70, 80)]))[0]).toBe(
      "Prompt version v4 made answers better than v3.",
    );
    const same = answerText(cmp([check("a", "A", 80, 81), check("b", "B", 80, 79)], side("v4", "live_sample")));
    expect(same[0]).toBe("Answers from v4 are about as good as from v3.");
    expect(same[1]).toBe("All 2 checks stayed within 2 points.");
    expect(same[2]).toContain("After: v4, live sample with 40 cases.");
  });

  it("lists every worse check when more than one got worse", () => {
    const c = cmp([check("a", "A", 90, 80), check("b", "B", 90, 70)]);
    expect(answerText(c)[1]).toBe('"B" went from 90 to 70 (down 20).');
  });
});

describe("Quality screen", () => {
  it("compares the newest two versions: Worse with the size of the change", async () => {
    renderAt("/apps/job-hunter/quality", "quality-regression");
    expect(await screen.findByText("Prompt version v4 made answers worse than v3.")).toBeInTheDocument();
    const row = screen.getByRole("row", { name: /Sticks to the sources/ });
    expect(within(row).getByText("Worse")).toBeInTheDocument();
    expect(within(row).getByText("−11.7")).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /Answers the question/ })).toHaveTextContent("Same");
    expect(screen.getByRole("heading", { name: "Cases that got worse (7)" })).toBeInTheDocument();
    const first = screen.getByText(/^q29: Sticks to the sources, 95 to 20/).closest("details") as HTMLElement;
    expect(within(first).getByText("Question")).toBeInTheDocument();
    expect(within(first).getByText(/Which of my skills match/)).toBeInTheDocument();
  });

  it("swaps before and after from the pickers", async () => {
    renderAt("/apps/job-hunter/quality?a=v4&b=v3", "quality-regression");
    expect(await screen.findByText("Prompt version v3 made answers better than v4.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("After"), { target: { value: "v4" } });
    expect(await screen.findByText("Pick two different versions to compare.")).toBeInTheDocument();
  });

  it("says why there is no question and answer when content was not saved", async () => {
    renderAt("/apps/job-hunter/quality?a=v4&b=v2", "healthy");
    expect(await screen.findByText(/made answers worse than v4/)).toBeInTheDocument();
    const first = document.querySelector("details") as HTMLElement; // one per case
    expect(within(first).getByText(/LLMOPS_CAPTURE_CONTENT=true/)).toBeInTheDocument();
    expect(within(first).queryByText("Question")).toBeNull();
  });

  it("labels live samples and explains why no single case is listed", async () => {
    renderAt("/apps/job-hunter/quality", "cost-spike");
    expect(await screen.findByText(/After: v4, live sample with 40 cases/)).toBeInTheDocument();
    const after = screen.getByLabelText("After");
    expect(within(after).getByRole("option", { name: "v4 - live sample, 90.5 / 100" })).toBeInTheDocument();
    expect(screen.getByText(/single cases cannot be matched/)).toBeInTheDocument();
  });

  it("invites a first quality check when there is none", async () => {
    renderAt("/apps/research-agent/quality", "healthy");
    expect(await screen.findByText("No quality checks yet.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Set up a quality check" })).toHaveAttribute("target", "_blank");
  });

  it("links the Overview quality vital to the comparison", async () => {
    renderAt("/apps/job-hunter", "quality-regression");
    const link = await screen.findByRole("link", { name: "Compare versions" });
    expect(link).toHaveAttribute("href", "/apps/job-hunter/quality");
  });
});
