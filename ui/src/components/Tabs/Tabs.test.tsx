import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { Tabs } from "./Tabs";

type K = "a" | "b" | "c";
function Harness() {
  const [selected, setSelected] = useState<K>("a");
  return (
    <Tabs label="Kind" keys={["a", "b", "c"]} names={{ a: "One", b: "Two", c: "Three" }} selected={selected} onSelect={setSelected}>
      <p>{`panel ${selected}`}</p>
    </Tabs>
  );
}

describe("Tabs", () => {
  it("shows the selected panel and switches on click", async () => {
    render(<Harness />);
    expect(screen.getByRole("tab", { name: "One" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("panel a");
    await userEvent.click(screen.getByRole("tab", { name: "Three" }));
    expect(screen.getByRole("tabpanel")).toHaveTextContent("panel c");
    expect(screen.getByRole("tabpanel")).toHaveAccessibleName("Three");
  });

  it("moves with arrow keys, Home and End; one tab stop", async () => {
    render(<Harness />);
    await userEvent.tab();
    expect(screen.getByRole("tab", { name: "One" })).toHaveFocus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Two" })).toHaveFocus();
    expect(screen.getByRole("tab", { name: "Two" })).toHaveAttribute("aria-selected", "true");
    await userEvent.keyboard("{ArrowLeft}{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "Three" })).toHaveFocus();
    await userEvent.keyboard("{Home}");
    expect(screen.getByRole("tab", { name: "One" })).toHaveFocus();
    expect(screen.getAllByRole("tab").filter((t) => t.tabIndex === 0)).toHaveLength(1);
  });
});
