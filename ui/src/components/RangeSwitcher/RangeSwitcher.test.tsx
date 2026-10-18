import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { RangeSwitcher } from "./RangeSwitcher";

describe("RangeSwitcher", () => {
  it("marks the current range and reports a new choice", async () => {
    const onChange = vi.fn();
    render(<RangeSwitcher value="24h" onChange={onChange} />);
    expect(screen.getByRole("button", { name: "Last 24 hours" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Last hour" })).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(screen.getByRole("button", { name: "Last 7 days" }));
    expect(onChange).toHaveBeenCalledWith("7d");
  });

  it("works from the keyboard", async () => {
    const onChange = vi.fn();
    render(<RangeSwitcher value="24h" onChange={onChange} />);
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Last hour" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    expect(onChange).toHaveBeenCalledWith("1h");
  });
});
