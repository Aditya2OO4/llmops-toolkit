import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { Summary } from "../../api/models";
import { SCENARIOS } from "../../mocks/scenarios";
import { Verdict, verdictText } from "./Verdict";

const NOW = 1_760_000_600;

function summary(name: keyof typeof SCENARIOS): Summary {
  const s = SCENARIOS[name](NOW);
  if (s.kind !== "data") throw new Error("not a data scenario");
  const first = Object.values(s.data.summaries)[0];
  if (!first) throw new Error("no summary");
  return first;
}

describe("verdictText", () => {
  it("says healthy with the request count and range in plain words", () => {
    expect(verdictText(summary("healthy"))).toEqual({
      headline: "Everything looks healthy.",
      detail: "job-hunter handled 1,240 requests in the last 24 hours. Nothing needs you.",
    });
  });

  it("names the app and the most urgent problem when critical", () => {
    const t = verdictText(summary("degraded"));
    expect(t.headline).toBe("job-hunter is having a problem right now.");
    expect(t.detail).toBe("12 of every 100 requests to /apply are failing");
  });

  it("counts things that need attention", () => {
    const t = verdictText(summary("cost-spike"));
    expect(t.headline).toBe("1 thing needs your attention.");
    expect(t.detail).toBe("Most urgent: Your AI spend is 2.4 times higher than usual");
  });

  it("says when the app went quiet", () => {
    const t = verdictText(summary("silent"));
    expect(t.headline).toBe("job-hunter went quiet 47 minutes ago.");
    expect(t.detail).toMatch(/^No requests have arrived since .+\. This can mean it is down/);
  });

  it("turns long silences into hours", () => {
    const s = { ...summary("silent"), verdict: { level: "silent" as const, top_insight_id: null, silent_minutes: 300 } };
    expect(verdictText(s).headline).toBe("job-hunter went quiet 5 hours ago.");
  });
});

describe("Verdict", () => {
  it("offers setup when nothing has arrived", () => {
    const s: Summary = { ...summary("healthy"), app: "new-app", verdict: { level: "no_data", top_insight_id: null, silent_minutes: null } };
    render(
      <MemoryRouter>
        <Verdict summary={s} />
      </MemoryRouter>,
    );
    expect(screen.getByText("We haven't heard from new-app yet.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open setup" })).toHaveAttribute("href", "/setup");
    expect(screen.getByText("Not set up")).toBeInTheDocument(); // status is a word, not just a color
  });

  it("shows status as icon plus word for every level", () => {
    for (const name of ["healthy", "degraded", "cost-spike", "silent"] as const) {
      const { container, unmount } = render(
        <MemoryRouter>
          <Verdict summary={summary(name)} />
        </MemoryRouter>,
      );
      const badge = container.querySelector("[data-level]:not(div)");
      expect(badge?.textContent?.trim().length).toBeGreaterThan(0);
      expect(badge?.querySelector("svg")).not.toBeNull();
      unmount();
    }
  });
});
