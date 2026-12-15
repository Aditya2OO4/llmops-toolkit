import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useRoutes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { en } from "../copy/en";
import { routes } from "../routes";
import { safeNext } from "./Login";

const login = vi.fn<(password: string) => Promise<void>>();
const logout = vi.fn<() => Promise<void>>();
const auth = { required: false, signed_in: true };
vi.mock("../api", async () => {
  const { mockApi } = await import("../api/mockClient");
  const api = { ...mockApi, login: (p: string) => login(p), logout: () => logout(), authStatus: async () => auth };
  return { api, isMock: false };
});
const openPage = vi.fn<(path: string) => void>();
vi.mock("../lib/nav", () => ({ openPage: (p: string) => openPage(p) }));

function Routes() {
  return useRoutes(routes);
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function submit(password: string) {
  fireEvent.change(await screen.findByLabelText(en.login.password), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: en.login.submit }));
}

afterEach(() => {
  login.mockReset();
  logout.mockReset();
  openPage.mockReset();
  auth.required = false;
});

describe("Login", () => {
  it("asks for the password and goes back where the person was", async () => {
    login.mockResolvedValue(undefined);
    renderAt("/login?next=%2Fapps%2Fdemo%2Frequests%3Frange%3D1h");
    expect(await screen.findByRole("heading", { name: en.login.question })).toBeInTheDocument();
    await submit("correct horse battery");
    await vi.waitFor(() => expect(openPage).toHaveBeenCalledWith("/apps/demo/requests?range=1h"));
    expect(login).toHaveBeenCalledWith("correct horse battery");
  });

  it("says plainly when the password is wrong or there were too many tries", async () => {
    const { ApiError } = await import("../api/models");
    login.mockRejectedValueOnce(new ApiError("http", "no", 401, "unauthorized"));
    renderAt("/login");
    await submit("nope");
    expect(await screen.findByRole("alert")).toHaveTextContent(en.login.wrong);
    expect(screen.getByLabelText(en.login.password)).toHaveAttribute("aria-invalid", "true");
    login.mockRejectedValueOnce(new ApiError("http", "wait", 429, "rate_limited"));
    fireEvent.click(screen.getByRole("button", { name: en.login.submit }));
    expect(await screen.findByRole("alert")).toHaveTextContent(en.login.wait);
    expect(openPage).not.toHaveBeenCalled();
  });

  it("never sends the person to another site after sign-in", () => {
    expect(safeNext("/apps/demo")).toBe("/apps/demo");
    expect(safeNext("/ui/traces/abc")).toBe("/ui/traces/abc");
    for (const bad of [null, "", "//evil.example", "/\\evil.example", "https://evil.example", "apps"]) {
      expect(safeNext(bad)).toBe("/");
    }
  });

  it("offers Sign out only when the server has a password", async () => {
    renderAt("/apps/demo");
    await screen.findAllByRole("link", { name: en.nav.overview });
    expect(screen.queryByRole("button", { name: en.shell.signOut })).toBeNull();
  });

  it("signs out and opens the Login screen", async () => {
    auth.required = true;
    logout.mockResolvedValue(undefined);
    renderAt("/apps/demo");
    fireEvent.click(await screen.findByRole("button", { name: en.shell.signOut }));
    await vi.waitFor(() => expect(openPage).toHaveBeenCalledWith("/login"));
    expect(logout).toHaveBeenCalled();
  });
});
