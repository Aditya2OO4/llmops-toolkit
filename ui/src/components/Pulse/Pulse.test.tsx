import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { pulse } from "../../mocks/scenarios/lib";
import { minuteHealth, Pulse } from "./Pulse";

describe("Pulse", () => {
  it("classifies minutes like the server", () => {
    expect(minuteHealth({ ts: 0, requests: 0, failed: 0, slow: false })).toBe("silent");
    expect(minuteHealth({ ts: 0, requests: 100, failed: 2, slow: true })).toBe("failing");
    expect(minuteHealth({ ts: 0, requests: 100, failed: 1, slow: true })).toBe("slow");
    expect(minuteHealth({ ts: 0, requests: 100, failed: 1, slow: false })).toBe("normal");
  });

  it("draws 60 minutes with gaps for silence, dots for failing, and a text equivalent", () => {
    const p = pulse(1_760_000_600, { seed: 3, perMinute: 10, failing: (i) => i === 59, silent: (i) => i < 5 });
    const { container } = render(<Pulse pulse={p} />);
    expect(container.querySelectorAll("[role=img] > [data-health]")).toHaveLength(60);
    expect(container.querySelectorAll("[role=img] > [data-health=silent] span")).toHaveLength(0);
    expect(container.querySelectorAll("[role=img] > [data-health=failing] span")).toHaveLength(2); // tick + dot
    expect(screen.getByRole("img")).toHaveAccessibleName(
      "Requests per minute, last hour. Last hour: 54 normal minutes, 1 failing, 5 silent.",
    );
    expect(screen.getByText("Failing")).toBeInTheDocument();
    expect(screen.queryByText("Slow")).not.toBeInTheDocument();
  });
});
