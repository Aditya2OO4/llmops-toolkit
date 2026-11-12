import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AppMap as Data } from "../api/models";
import { SCENARIOS } from "../mocks/scenarios";
import { routes } from "../routes";
import { answerLines } from "./AppMap";

vi.mock("../api", async () => {
  const { mockApi } = await import("../api/mockClient");
  return { api: mockApi, isMock: false };
});

function Routes() {
  return useRoutes(routes);
}

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{`${loc.pathname}${loc.search}`}</output>;
}

function renderAt(path: string, scenario: string, shape = "") {
  window.history.replaceState(null, "", `/?scenario=${scenario}${shape ? `&map=${shape}` : ""}`);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Routes />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

/** A wide window: the picture is offered (jsdom has no layout, so the media query is faked). */
function wideWindow() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.includes("min-width: 768px"),
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

const MAP = "/apps/job-hunter/map";
const fixture = (scenario: "healthy" | "degraded"): Data => {
  const s = SCENARIOS[scenario](1_760_000_600);
  if (s.kind !== "data") throw new Error("expected data");
  return s.data.maps["job-hunter"] as Data;
};

describe("App map answer", () => {
  it("says how many steps there are, where the time goes and what it does", () => {
    const lines = answerLines(fixture("healthy"), "job-hunter");
    expect(lines[0]).toBe("job-hunter has 7 steps.");
    expect(lines[1]).toBe("Most of the time goes to score_resume, which asks the AI model.");
    expect(lines).toHaveLength(2);
  });

  it("names the failing step in words anyone can read", () => {
    const lines = answerLines(fixture("degraded"), "job-hunter");
    expect(lines.at(-1)).toBe("POST /apply is failing: 12 of every 100 calls failed.");
  });

  it("does not say 'most' when no step has half of the time", () => {
    const map = fixture("healthy");
    const spread = { ...map, steps: map.steps.map((s) => ({ ...s, time_share: 0.14 })) };
    expect(answerLines(spread, "job-hunter")[1]).toMatch(/^The most time goes to /);
  });
});

describe("App map screen", () => {
  it("shows the question, the answer and every step most time first", async () => {
    renderAt(MAP, "healthy");
    expect(await screen.findByRole("heading", { level: 1, name: "How does my app work, and where do time and money go?" })).toBeInTheDocument();
    expect(await screen.findByText("Most of the time goes to score_resume, which asks the AI model.")).toBeInTheDocument();
    const steps = await screen.findByRole("region", { name: "Steps, most time first" });
    const rows = within(steps).getAllByRole("button");
    expect(rows).toHaveLength(7);
    expect(rows[0]).toHaveAccessibleName("score_resume");
    expect(screen.getByText(/Based on what ran in the last 24 hours/)).toBeInTheDocument();
  });

  it("opens a step: where it lives, who calls it, and closes with Escape back on the same step", async () => {
    renderAt(MAP, "healthy");
    const row = await screen.findByRole("button", { name: "score_resume" });
    fireEvent.click(row);
    const panel = await screen.findByRole("region", { name: "score_resume" });
    expect(row).toHaveAttribute("aria-expanded", "true");
    expect(within(panel).getByText("job_hunter.pipeline.score_resume in job_hunter/pipeline.py, line 74")).toBeInTheDocument();
    expect(within(panel).getByText(/As last seen/)).toBeInTheDocument();
    expect(within(panel).getByText("Called by")).toBeInTheDocument();
    expect(within(panel).getByText(/POST \/apply/)).toBeInTheDocument();
    expect(screen.getByTestId("where").textContent).toContain("step=st_37bdcc855e2d");
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("region", { name: "score_resume" })).not.toBeInTheDocument());
    expect(row).toHaveFocus();
  });

  it("links a failing endpoint to its failed requests and its last failure to that request", async () => {
    renderAt(MAP, "degraded");
    fireEvent.click(await screen.findByRole("button", { name: "POST /apply" }));
    const panel = await screen.findByRole("region", { name: "POST /apply" });
    const failed = within(panel).getByRole("link", { name: "See failed requests" });
    expect(failed).toHaveAttribute("href", "/apps/job-hunter/requests?tab=failed&route=%2Fapply");
    const open = within(panel).getByRole("link", { name: "Open that request" });
    expect(open.getAttribute("href")).toMatch(/\/requests\/[0-9a-f]{32}/);
    expect(within(panel).getByText(/Last failed .* with RateLimitError\./)).toBeInTheDocument();
  });

  it("says a step has no place of its own in the code when it happens inside another step", async () => {
    renderAt(MAP, "healthy");
    fireEvent.click(await screen.findByRole("button", { name: "SELECT" }));
    expect(await screen.findByText(/happens inside another step/)).toBeInTheDocument();
  });

  it("asks for more traffic instead of comparing with nothing", async () => {
    renderAt("/apps/research-agent/map", "healthy");
    fireEvent.click(await screen.findByRole("button", { name: "answer" }));
    expect(await screen.findByText("Needs more traffic to compare with usual.")).toBeInTheDocument();
  });

  it("is still learning with few requests and makes no claims", async () => {
    renderAt(MAP, "healthy", "learning");
    expect(await screen.findByText(/Still learning how your app works/)).toBeInTheDocument();
    expect(screen.queryByText(/Most of the time goes to/)).not.toBeInTheDocument();
    expect(screen.queryByText(/The most time goes to/)).not.toBeInTheDocument();
  });

  it("with only endpoints, shows how to see inside a request", async () => {
    renderAt(MAP, "healthy", "endpoints-only");
    expect(await screen.findByText(/Only your endpoints show so far/)).toBeInTheDocument();
    expect(screen.getByText(/lo\.span\("find_documents"\)/)).toBeInTheDocument();
  });

  it("with an old toolkit, says how to see where each step lives", async () => {
    renderAt(MAP, "healthy", "old-sdk");
    expect(await screen.findByText(/Update the llmops toolkit in your app to see where each step lives/)).toBeInTheDocument();
  });

  it("with 80 steps, shows the most important ones and says how many are left out", async () => {
    renderAt(MAP, "healthy", "big");
    expect(await screen.findByText(/20 more steps are not shown/)).toBeInTheDocument();
    const steps = await screen.findByRole("region", { name: "Steps, most time first" });
    expect(within(steps).getAllByRole("button")).toHaveLength(60);
  });

  it("sends a fresh install to Setup", async () => {
    renderAt(MAP, "empty");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/setup"));
  });

  it("is in the navigation and opens with g then m", async () => {
    renderAt("/apps/job-hunter", "healthy");
    expect((await screen.findAllByRole("link", { name: "App map" })).length).toBeGreaterThan(0);
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "m" });
    await waitFor(() => expect(screen.getByTestId("where").textContent).toContain("/apps/job-hunter/map"));
  });
});

describe("App map picture", () => {
  it("is the default on a wide window: one box per step, in the view the person can switch", async () => {
    wideWindow();
    renderAt(MAP, "healthy");
    const picture = await screen.findByRole("region", { name: "Picture of how your app works" });
    expect(within(picture).getAllByRole("button")).toHaveLength(7);
    expect(screen.getByRole("button", { name: "Picture" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    expect(await screen.findByRole("region", { name: "Steps, most time first" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Picture of how your app works" })).not.toBeInTheDocument();
  });

  it("is not offered on a narrow window: no View switch, the list only", async () => {
    renderAt(MAP, "healthy");
    expect(await screen.findByRole("region", { name: "Steps, most time first" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Picture" })).not.toBeInTheDocument();
  });

  it("keeps every box a button with only the step's name in it, and says the rest in text", async () => {
    wideWindow();
    renderAt(MAP, "degraded");
    const apply = await screen.findByRole("button", { name: "POST /apply" });
    expect(apply).toHaveTextContent(/^POST \/apply$/);
    expect(apply).toHaveAccessibleDescription(/67 failed/);
  });

  it("with too many steps shows the 25 most important and offers the whole list", async () => {
    wideWindow();
    renderAt(`${MAP}?view=picture`, "healthy", "big");
    expect(await screen.findByText("The picture shows the 25 most important of 60 steps.")).toBeInTheDocument();
    const picture = screen.getByRole("region", { name: "Picture of how your app works" });
    expect(within(picture).getAllByRole("button")).toHaveLength(25);
    fireEvent.click(screen.getByRole("button", { name: "Show all steps as a list" }));
    const steps = await screen.findByRole("region", { name: "Steps, most time first" });
    expect(within(steps).getAllByRole("button")).toHaveLength(60);
  });

  it("show: cost changes the line under each step", async () => {
    wideWindow();
    renderAt(`${MAP}?show=cost`, "healthy");
    const box = await screen.findByRole("button", { name: "score_resume" });
    expect(box).toHaveAccessibleDescription(/^cost \$0\.2/);
  });

  it("lists the same numbers as a table behind a fold", async () => {
    wideWindow();
    renderAt(MAP, "healthy");
    const fold = await screen.findByText("See the numbers");
    fireEvent.click(fold);
    const table = await screen.findByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(8); // header + 7 steps
    expect(within(table).getByRole("rowheader", { name: "score_resume" })).toBeInTheDocument();
  });
});

describe("App map and the request story", () => {
  it("each step of a story links to that step on the map", async () => {
    renderAt("/requests/4bf92f3577b34da6a3ce929d0e0e4736", "healthy");
    const links = await screen.findAllByRole("link", { name: /^See this step on the app map: / });
    expect(links.length).toBeGreaterThanOrEqual(3);
    const hrefs = links.map((l) => l.getAttribute("href"));
    expect(hrefs).toContain("/apps/job-hunter/map?step=st_407b8864ea7f"); // POST /apply
    expect(hrefs).toContain("/apps/job-hunter/map?step=st_37bdcc855e2d"); // score_resume
  });

  it("keeps the range and environment the person was looking at", async () => {
    renderAt("/requests/4bf92f3577b34da6a3ce929d0e0e4736?range=7d", "healthy");
    const [first] = await screen.findAllByRole("link", { name: /^See this step on the app map: / });
    expect(first?.getAttribute("href")).toMatch(/^\/apps\/job-hunter\/map\?range=7d&step=st_/);
  });

  it("opens the linked step when the map is opened from the story", async () => {
    renderAt("/apps/job-hunter/map?step=st_37bdcc855e2d", "healthy");
    expect(await screen.findByRole("region", { name: "score_resume" })).toBeInTheDocument();
  });

  it("says so when the linked step has not run in the range", async () => {
    renderAt("/apps/job-hunter/map?step=st_000000000000", "healthy");
    expect(await screen.findByText("That step has not run in the last 24 hours.")).toBeInTheDocument();
  });
});
