import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { routes } from "../routes";
import { offsetLabel, toRequest } from "./Alerts";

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

const FORM = {
  enabled: true,
  scope: "guard" as const,
  webhookUrl: "",
  webhookSecret: "",
  emails: "a@example.com, b@example.com ,",
  quietEnabled: false,
  quietStart: 22,
  quietEnd: 7,
  quietAllowAction: false,
  offset: 330,
  digestHour: 9,
};

describe("Alerts helpers", () => {
  it("shows a time zone as hours and minutes from UTC", () => {
    expect(offsetLabel(0)).toBe("+0:00");
    expect(offsetLabel(330)).toBe("+5:30");
    expect(offsetLabel(-480)).toBe("-8:00");
  });

  it("empty webhook boxes mean keep, the remove button means clear, emails are split", () => {
    const kept = toRequest(FORM);
    expect(kept.webhook_url).toBeNull();
    expect(kept.webhook_secret).toBeNull();
    expect(kept.emails).toEqual(["a@example.com", "b@example.com"]);
    expect(toRequest({ ...FORM, webhookUrl: " https://x.test/h " }).webhook_url).toBe("https://x.test/h");
    expect(toRequest(FORM, true)).toMatchObject({ webhook_url: "", webhook_secret: "" });
  });
});

describe("Alerts screen", () => {
  it("starts off, can be set up, saved and tested, and says nothing is blocked", async () => {
    const user = userEvent.setup();
    renderAt("/apps/job-hunter/alerts", "unusual-visitors");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Will I hear about it when something is unusual?");
    expect(await screen.findByText(/Alerts are off/)).toBeInTheDocument();
    expect(screen.getByText("Nothing has been sent yet.")).toBeInTheDocument();
    expect(screen.getByText("Alerts only tell you. Nothing is ever blocked.")).toBeInTheDocument();

    // A test with nowhere to send says so in plain words.
    await user.click(screen.getByRole("button", { name: "Send a test message" }));
    expect(await screen.findByText("Add a webhook or an email address and save first.")).toBeInTheDocument();

    await user.click(screen.getByLabelText("Send me alerts for this app"));
    await user.type(screen.getByLabelText("Webhook address"), "https://hooks.example.com/abcd");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved.")).toBeInTheDocument();
    expect(await screen.findByText(/Alerts are on\. We will tell you/)).toBeInTheDocument();
    // The saved address is shown only as a hint, never put back in the box.
    expect(screen.getByText(/Saved: hooks\.example\.com\/\.\.\.abcd/)).toBeInTheDocument();
    expect(screen.getByLabelText("Webhook address")).toHaveValue("");

    await user.click(screen.getByRole("button", { name: "Send a test message" }));
    expect(await screen.findByText("The test message arrived at your webhook.")).toBeInTheDocument();
    expect(await screen.findByText("Test message")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Remove the webhook" }));
    expect(await screen.findByText(/nowhere to send them yet/)).toBeInTheDocument();
  });

  it("g then n opens it from another screen", async () => {
    renderAt("/apps/job-hunter/attention", "unusual-visitors");
    await screen.findByRole("heading", { name: "What should I fix first?" });
    expect(screen.getByRole("link", { name: "Set up alerts" })).toHaveAttribute("href", expect.stringContaining("/apps/job-hunter/alerts"));
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "n" });
    expect(await screen.findByRole("heading", { name: "Will I hear about it when something is unusual?" })).toBeInTheDocument();
  });
});
