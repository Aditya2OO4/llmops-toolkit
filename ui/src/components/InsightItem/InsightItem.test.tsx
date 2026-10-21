import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { Insight } from "../../api/models";
import { SCENARIOS } from "../../mocks/scenarios";
import { evidenceHref, InsightItem, numberRow } from "./InsightItem";

const NOW = 1_760_000_600;

function fixture(scenario: "degraded" | "cost-spike", pick: (lists: { open: Insight[]; resolved: Insight[] }) => Insight) {
  const s = SCENARIOS[scenario](NOW);
  if (s.kind !== "data") throw new Error("data scenario expected");
  return pick(s.data.insights["job-hunter"]!);
}

function show(insight: Insight, onSnooze?: (id: string) => void, snoozing = false) {
  render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <InsightItem insight={insight} app="job-hunter" keep="?range=1h" now={NOW} onSnooze={onSnooze} snoozing={snoozing} />
    </MemoryRouter>,
  );
}

describe("InsightItem", () => {
  it("shows the finding, why it matters, what to check, evidence and a snooze button", () => {
    const onSnooze = vi.fn();
    show(fixture("degraded", (l) => l.open[0]!), onSnooze);
    const item = screen.getByRole("article", { name: "12 of every 100 requests to /apply are failing" });
    expect(within(item).getByText("Needs action")).toBeInTheDocument();
    expect(within(item).getByText("Started 14 minutes ago")).toBeInTheDocument();
    expect(within(item).getByText("People using /apply are seeing errors right now.")).toBeInTheDocument();
    expect(within(item).getAllByRole("listitem").map((li) => li.textContent)).toContain("Open a failed request and read its story");
    expect(within(item).getByRole("link", { name: "See failed requests" })).toHaveAttribute(
      "href",
      "/apps/job-hunter/requests?range=1h&tab=failed&route=%2Fapply",
    );
    fireEvent.click(within(item).getByRole("button", { name: "Snooze for 24 hours" }));
    expect(onSnooze).toHaveBeenCalledWith("ins_degraded_err");
  });

  it("explains how we decided, with the numbers, behind a disclosure", () => {
    show(fixture("degraded", (l) => l.open[0]!));
    const summary = screen.getByText("How we decided");
    expect(summary.closest("details")).not.toHaveAttribute("open");
    fireEvent.click(summary);
    expect(screen.getByText(/Rule ERR-001\. Flags come from simple rules/)).toBeInTheDocument();
    expect(screen.getByText("failed share").nextSibling).toHaveTextContent("12%");
  });

  it("does not snooze twice while a snooze is on its way", () => {
    const onSnooze = vi.fn();
    show(fixture("degraded", (l) => l.open[0]!), onSnooze, true);
    const button = screen.getByRole("button", { name: "Snoozing" });
    expect(button).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(button);
    expect(onSnooze).not.toHaveBeenCalled();
  });

  it("a snoozed finding says until when, and offers no snooze", () => {
    show(fixture("cost-spike", (l) => l.open[1]!), vi.fn());
    expect(screen.getByText(/^Snoozed until .+\. It shows again sooner if it gets worse\.$/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("a resolved finding says when it ended and how long it lasted", () => {
    show(fixture("degraded", (l) => l.resolved[0]!), vi.fn());
    expect(screen.getByText("Resolved 2 hours ago, after 65 minutes")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("evidence helpers", () => {
  it("formats the numbers for people", () => {
    expect(numberRow("failed_share", 0.031)).toEqual(["failed share", "3.1%"]);
    expect(numberRow("slow_ms", 9750)).toEqual(["slow ms", "9.8 s"]);
    expect(numberRow("cost_usd", 1.21)).toEqual(["cost usd", "$1.21"]);
    expect(numberRow("requests", 212)).toEqual(["requests", "212"]);
  });

  it("keeps the view's environment and range in evidence links", () => {
    const link = { kind: "ai" as const, label: "Open AI usage", query: {} };
    expect(evidenceHref("my app", link, "?env=staging")).toBe("/apps/my%20app/ai?env=staging");
  });
});
