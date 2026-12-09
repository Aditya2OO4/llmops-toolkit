import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { KINDS, KNOWN_TRACE, story } from "../mocks/scenarios/requests";
import { routes } from "../routes";
import { storyText, timeline } from "./RequestStory";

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
      <MemoryRouter initialEntries={[path]}>
        <Routes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => sessionStorage.clear());

const known = story(KNOWN_TRACE, 1_760_000_000, "job-hunter", "production", KINDS.apply);

describe("request story logic", () => {
  it("says how long it took and how much was the AI", () => {
    expect(storyText(known)).toEqual([
      "This request took 2.4 s.",
      "About 2.1 s of that (87.5%) was waiting for the AI model (groq, llama-3.3-70b).",
    ]);
    const failed = story("f".repeat(32), 1_760_000_000, "job-hunter", "production", KINDS.applyFails);
    expect(storyText(failed)).toEqual(["This request failed after 0.3 s with error 500.", "It did not use the AI model."]);
  });

  it("says the request's own length when a judge ran after the response", () => {
    // Online eval adds judge spans to the trace after the response, so total_ms is longer than the request.
    expect(storyText({ ...known, total_ms: known.total_ms + 2500 })[0]).toBe("This request took 2.4 s.");
  });

  it("puts logs at the moment they happened, between the steps, and ends with the response", () => {
    const lines = timeline(known).map((l) => ("step" in l ? l.step.label : "log" in l ? `log ${l.log.message}` : "end"));
    expect(lines).toEqual([
      "Your app received the request",
      "log scoring resume",
      "Looked something up in the database",
      "Asked the AI model",
      "log asked the model to score the resume",
      "Ran a background job",
      "log score saved",
      "end",
    ]);
  });
});

describe("request story screen", () => {
  it("answers first, then steps with their names, details and logs", async () => {
    renderAt(`/requests/${KNOWN_TRACE}`, "healthy");
    expect(await screen.findByText("This request took 2.4 s.")).toBeInTheDocument();
    expect(screen.getByText(/The AI read and wrote 1,052 words \(tokens\): 812 in, 240 out\. It cost \$0\.0004\./)).toBeInTheDocument();
    const steps = screen.getByRole("list", { name: "" }).closest("section") ?? document.body;
    expect(within(steps as HTMLElement).getByText("llama-3.3-70b: 812 tokens in, 240 out, $0.0004")).toBeInTheDocument();
    expect(screen.getByText("Includes 3 log lines from this request, at the moment they were written.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "All requests for job-hunter" })).toHaveAttribute("href", "/apps/job-hunter/requests");
    fireEvent.click(screen.getByText("Details"));
    expect(screen.getByText("Raw spans (4)")).toBeInTheDocument();
    expect(screen.getByText(KNOWN_TRACE)).toBeInTheDocument();
  });

  it("an unknown request says why and offers a way back", async () => {
    renderAt(`/requests/${"0".repeat(32)}`, "healthy");
    expect(await screen.findByText("There is no request with this id. Stories are kept for 7 days.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open overview" })).toBeInTheDocument();
  });
});
