import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { CodeSnippet } from "./CodeSnippet";

describe("CodeSnippet", () => {
  it("copies the code and says so", async () => {
    const user = userEvent.setup();
    const write = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
    render(<CodeSnippet code="pip install x" label="Install" />);
    expect(screen.getByLabelText("Install")).toHaveTextContent("pip install x");
    await user.click(screen.getByRole("button", { name: "Copy: Install" }));
    expect(write).toHaveBeenCalledWith("pip install x");
    expect(screen.getByRole("status")).toHaveTextContent("Copied");
  });

  it("tells the person to copy by hand when the browser refuses", async () => {
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
    render(<CodeSnippet code="x" label="Install" />);
    await user.click(screen.getByRole("button", { name: "Copy: Install" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not copy");
  });
});
