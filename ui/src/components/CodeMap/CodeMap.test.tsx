import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useLocation, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "../../routes";

vi.mock("../../api", async () => {
  const { mockApi } = await import("../../api/mockClient");
  return { api: mockApi, isMock: false };
});

function Routes() {
  return useRoutes(routes);
}

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{`${loc.pathname}${loc.search}`}</output>;
}

function renderAt(path: string, scenario = "healthy") {
  window.history.replaceState(null, "", `/?scenario=${scenario}`);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function wideWindow(wide: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: wide && query.includes("min-width: 768px"),
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

afterEach(() => {
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

const CODE = "/apps/job-hunter/map?see=code";

describe("App map: All code", () => {
  it("switches from What ran to All code and back", async () => {
    wideWindow(false);
    renderAt("/apps/job-hunter/map");
    fireEvent.click(await screen.findByRole("button", { name: "All code" }));
    expect(await screen.findByText("Your code has 16 parts the map can name.")).toBeInTheDocument();
    expect(screen.getByTestId("where")).toHaveTextContent("see=code");
    fireEvent.click(screen.getByRole("button", { name: "What ran" }));
    expect(screen.getByTestId("where")).not.toHaveTextContent("see=code");
  });

  it("answers first: parts, never seen running, and the calls it could not follow", async () => {
    wideWindow(false);
    renderAt(CODE);
    expect(await screen.findByText("3 of them were never seen running in the last 24 hours.")).toBeInTheDocument();
    expect(screen.getByText(/3 calls could not be followed/)).toBeInTheDocument();
    expect(screen.getByText(/Read from your code without running it/)).toBeInTheDocument();
  });

  it("marks parts that never ran, and says why others have no numbers", async () => {
    wideWindow(false);
    renderAt(CODE);
    await screen.findByRole("heading", { name: "Parts of your code" });
    const row = (name: string) => screen.getByRole("button", { name }).closest("li") as HTMLElement;
    expect(within(row("DELETE /jobs/{job_id}")).getByText("Never seen running")).toBeInTheDocument();
    expect(within(row("weekly_digest")).getByText("Never seen running")).toBeInTheDocument();
    expect(within(row("anthropic call in cover_letter")).getByText("Not measured")).toBeInTheDocument();
    expect(within(row("PostgreSQL")).getByText("Not measured on its own")).toBeInTheDocument();
    expect(within(row("POST /apply")).getByText(/^ran [\d,]+ times$/)).toBeInTheDocument();
  });

  it("filters by kind and finds by name, path or file", async () => {
    wideWindow(false);
    renderAt(CODE);
    const show = await screen.findByLabelText("Show");
    fireEvent.change(show, { target: { value: "llm_call" } });
    expect(screen.getAllByRole("button", { name: /call in/ })).toHaveLength(3);
    expect(screen.queryByRole("button", { name: "POST /apply" })).not.toBeInTheDocument();
    expect(screen.getByTestId("where")).toHaveTextContent("type=llm_call");
    fireEvent.change(show, { target: { value: "all" } });
    fireEvent.change(screen.getByLabelText("Find"), { target: { value: "letters.py" } });
    expect(screen.getByRole("button", { name: "cover_letter" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "anthropic call in cover_letter" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "GET /jobs" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Find"), { target: { value: "nothing-matches-this" } });
    expect(screen.getByText("Nothing matches. Try another word, or show everything.")).toBeInTheDocument();
  });

  it("opens a part: file and line, what it does, its numbers and its arrows", async () => {
    wideWindow(false);
    renderAt(CODE);
    fireEvent.click(await screen.findByRole("button", { name: "POST /apply" }));
    const panel = screen.getByRole("region", { name: "POST /apply" });
    expect(within(panel).getByText("job_hunter/api/apply.py, line 24")).toBeInTheDocument();
    expect(within(panel).getByText("Score a resume against a job and email the result.")).toBeInTheDocument();
    expect(within(panel).getByText("From the first line of its docstring.")).toBeInTheDocument();
    expect(within(panel).getByText(/^In the last 24 hours · typically/)).toBeInTheDocument();
    expect(within(panel).getByText("It starts")).toBeInTheDocument();
    fireEvent.click(within(panel).getByRole("button", { name: "Show score_resume" }));
    expect(screen.getByTestId("where")).toHaveTextContent("part=job_hunter.pipeline.score_resume");
  });

  it("explains a part the toolkit cannot measure", async () => {
    wideWindow(false);
    renderAt(CODE);
    fireEvent.click(await screen.findByRole("button", { name: "anthropic call in cover_letter" }));
    const panel = screen.getByRole("region", { name: "anthropic call in cover_letter" });
    expect(within(panel).getByText(/only sees AI calls inside a function marked with @lo.track_llm/)).toBeInTheDocument();
    expect(within(panel).getByText("Called on lines 15, 22")).toBeInTheDocument();
  });

  it("lists what ran but is not in the code, and the files it could not read", async () => {
    wideWindow(false);
    renderAt(CODE);
    expect(await screen.findByRole("heading", { name: "Ran, but not found in the code" })).toBeInTheDocument();
    expect(screen.getByText("cleanup_uploads")).toBeInTheDocument();
    expect(screen.getByText("1 file could not be read")).toBeInTheDocument();
  });

  it("draws a picture on a wide screen, with every part a button", async () => {
    wideWindow(true);
    renderAt(CODE);
    expect(await screen.findByRole("region", { name: "Picture of your code" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "weekly_digest" }));
    expect(screen.getByRole("region", { name: "weekly_digest" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    expect(screen.queryByRole("region", { name: "Picture of your code" })).not.toBeInTheDocument();
  });

  it("shows how to turn it on when the server has no code folder", async () => {
    wideWindow(false);
    renderAt("/apps/research-agent/map?see=code");
    expect(await screen.findByText("See every part of your code here, including the parts that never ran.")).toBeInTheDocument();
    expect(screen.getByText("LLMOPS_CODE_MAP_ROOT=/path/to/your/app")).toBeInTheDocument();
    expect(screen.getByText(/never run, changed or uploaded/)).toBeInTheDocument();
  });
});
