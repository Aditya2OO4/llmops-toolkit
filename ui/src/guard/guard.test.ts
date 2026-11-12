// G1: guard.js privacy and behavior (docs/GUARD.md Section 6). The script is plain ES5 served by the server;
// it is run here, in jsdom, exactly as the browser runs it.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const CODE = readFileSync(resolve(process.cwd(), "../llmops_server/guard/guard.js"), "utf-8");
// The documented payload (docs/EVENT_CONTRACT.md "interaction"): nothing else may ever be sent.
const FIELDS = [
  "autofill", "click_gap_ms_median", "click_gap_ms_p10", "clicks", "env", "form_fields", "form_fill_ms", "input_mode",
  "keys", "ms_to_first_action", "nav_gap_ms_min", "page", "pages_per_min", "pointer_moved_before_click",
  "scrolled_before_click", "service", "ts", "type", "untrusted_events",
];

interface Sent {
  url: string;
  events: Record<string, unknown>[];
}
let sent: Sent[];
let listeners: [EventTarget, string, EventListenerOrEventListenerObject][];

function attrs(extra: Record<string, string> = {}) {
  const all: Record<string, string> = { "data-service": "shop", "data-env": "test", "data-key": "k123", ...extra };
  return { src: "http://127.0.0.1:8765/guard.js", getAttribute: (n: string) => all[n] ?? null };
}

function load(extra: Record<string, string> = {}) {
  Object.defineProperty(document, "currentScript", { value: attrs(extra), configurable: true });
  (0, eval)(CODE);
}

const flush = () => window.dispatchEvent(new Event("pagehide"));
const click = (detail = 1) => document.body.dispatchEvent(new MouseEvent("click", { bubbles: true, detail }));

beforeEach(() => {
  sent = [];
  listeners = [];
  vi.useFakeTimers();
  vi.stubGlobal(
    "Blob",
    class {
      constructor(readonly parts: string[]) {}
    },
  );
  Object.defineProperty(navigator, "sendBeacon", {
    configurable: true,
    value: (url: string, blob: { parts: string[] }) => {
      sent.push({ url, events: JSON.parse(blob.parts.join("")) });
      return true;
    },
  });
  for (const target of [document, window]) {
    const add = target.addEventListener.bind(target) as (...a: unknown[]) => void;
    vi.spyOn(target, "addEventListener").mockImplementation(((...args: unknown[]) => {
      listeners.push([target, args[0] as string, args[1] as EventListener]);
      add(...args);
    }) as never);
  }
  Object.defineProperty(navigator, "doNotTrack", { configurable: true, value: null });
  Object.defineProperty(navigator, "globalPrivacyControl", { configurable: true, value: undefined });
  sessionStorage.clear();
  window.history.pushState(null, "", "/search");
});

afterEach(() => {
  for (const [target, type, fn] of listeners) target.removeEventListener(type, fn, true);
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  delete (window as unknown as Record<string, unknown>).__llmopsGuard;
  document.body.innerHTML = "";
});

describe("guard.js", () => {
  it("is smaller than 5 KB", () => {
    // Count line feeds only: a Windows checkout turns them into CRLF (+1 byte a line); CI and the wheel use LF.
    expect(Buffer.byteLength(CODE.replace(/\r\n/g, "\n"))).toBeLessThan(5 * 1024);
  });

  it("sends nothing when Do Not Track is on", () => {
    Object.defineProperty(navigator, "doNotTrack", { configurable: true, value: "1" });
    load();
    click();
    flush();
    expect(sent).toEqual([]);
    expect(listeners).toEqual([]); // not even listening
  });

  it("sends nothing when Global Privacy Control is on", () => {
    Object.defineProperty(navigator, "globalPrivacyControl", { configurable: true, value: true });
    load();
    click();
    flush();
    expect(sent).toEqual([]);
    expect(listeners).toEqual([]);
  });

  it("does nothing without a service or key, and never throws", () => {
    expect(() => load({ "data-key": "" })).not.toThrow();
    click();
    flush();
    expect(sent).toEqual([]);
  });

  it("sends only the documented fields, to the server it came from, with the beacon key", () => {
    load();
    click();
    flush();
    expect(sent).toHaveLength(1);
    expect(sent[0]?.url).toBe("http://127.0.0.1:8765/v1/ingest?key=k123");
    const event = sent[0]?.events[0] ?? {};
    expect(Object.keys(event).sort()).toEqual(FIELDS);
    expect(event).toMatchObject({ type: "interaction", service: "shop", env: "test", page: "/search", clicks: 1 });
  });

  it("never collects what people type, form values or page text", () => {
    document.body.innerHTML = `<p>Dear Alice, your card 4111 1111 1111 1111</p>
      <form id="f"><input id="a" name="name"><input id="b" name="pw" type="password"><button>Go</button></form>`;
    load();
    const a = document.getElementById("a") as HTMLInputElement;
    const b = document.getElementById("b") as HTMLInputElement;
    for (const [el, text] of [[a, "alice-secret"], [b, "hunter2-password"]] as const) {
      el.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
      el.value = text;
      el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: text }));
      el.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: "s" }));
    }
    document.getElementById("f")?.dispatchEvent(new Event("submit", { bubbles: true }));
    flush();
    const text = JSON.stringify(sent);
    for (const secret of ["alice-secret", "hunter2", "Alice", "4111", "name", "pw"]) expect(text).not.toContain(secret);
    expect(sent[0]?.events[0]).toMatchObject({ keys: 2, form_fields: 2 });
  });

  it("measures the gap between clicks", () => {
    load();
    for (let i = 0; i < 9; i++) {
      click();
      vi.advanceTimersByTime(80);
    }
    flush();
    const e = sent[0]?.events[0] as Record<string, number>;
    expect(e.clicks).toBe(9);
    expect(e.click_gap_ms_p10).toBeGreaterThanOrEqual(75);
    expect(e.click_gap_ms_p10).toBeLessThanOrEqual(85);
  });

  it("treats keyboard and assistive-technology activation as keys, not fast clicks", () => {
    load();
    for (let i = 0; i < 12; i++) click(0); // detail 0: Enter/Space or a screen reader's virtual click
    flush();
    expect(sent[0]?.events[0]).toMatchObject({ clicks: 0, keys: 12, click_gap_ms_p10: null, input_mode: "keyboard_only" });
  });

  it("reports touch separately from mouse", () => {
    load();
    const down = new Event("pointerdown", { bubbles: true });
    Object.assign(down, { pointerType: "touch" });
    document.dispatchEvent(down);
    click();
    flush();
    expect(sent[0]?.events[0]).toMatchObject({ input_mode: "touch" });
  });

  it("counts script-made events as untrusted", () => {
    load();
    click();
    click();
    flush();
    expect(sent[0]?.events[0]).toMatchObject({ untrusted_events: 2 }); // dispatchEvent() events are not trusted
  });

  it("flags autofill and pasting so fast forms are not mistaken for scripts", () => {
    document.body.innerHTML = `<form id="f"><input id="a"><input id="b"><input id="c"><input id="d"><input id="e"></form>`;
    load();
    const first = document.getElementById("a") as HTMLInputElement;
    first.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
    for (const id of ["a", "b", "c", "d", "e"]) {
      const field = document.getElementById(id) as HTMLInputElement;
      field.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertReplacementText" }));
    }
    document.getElementById("f")?.dispatchEvent(new Event("submit", { bubbles: true }));
    expect(sent[0]?.events[0]).toMatchObject({ autofill: true, form_fields: 5 });
  });

  it("counts page loads in the last minute and the shortest gap, keeping only numbers", () => {
    sessionStorage.setItem("_lg", JSON.stringify([Date.now() - 2000, Date.now() - 1990]));
    load();
    flush();
    const e = sent[0]?.events[0] as Record<string, number>;
    expect(e.pages_per_min).toBe(3);
    expect(e.nav_gap_ms_min).toBeLessThanOrEqual(10);
    expect(sessionStorage.getItem("_lg")).toMatch(/^\[[\d,]+\]$/);
  });

  it("keeps ids and long segments out of the page it reports", () => {
    window.history.pushState(null, "", "/users/12345/orders/alice@example.com");
    load();
    flush();
    expect(sent[0]?.events[0]).toMatchObject({ page: "/users/:id/orders/:id" });
  });

  it("sends a fixed template when the page names one (data-page)", () => {
    window.history.pushState(null, "", "/users/jane-doe/orders/17");
    load({ "data-page": "/users/:name/orders/:id" });
    flush();
    expect(sent[0]?.events[0]).toMatchObject({ page: "/users/:name/orders/:id" });
  });

  it("names only the first segments the owner listed and hides the rest (data-pages)", () => {
    window.history.pushState(null, "", "/users/jane-doe/settings");
    load({ "data-pages": "users,cart" });
    flush();
    expect(sent[0]?.events[0]).toMatchObject({ page: "/users/:id/:id" });
  });

  it("calls a first segment that is not on the list :other, and keeps the home page as it is", () => {
    window.history.pushState(null, "", "/private-name/x");
    load({ "data-pages": "users" });
    flush();
    expect(sent[0]?.events[0]).toMatchObject({ page: "/:other/:id" });
  });

  it("keeps the home page as it is when a list is given", () => {
    window.history.pushState(null, "", "/");
    load({ "data-pages": "users" });
    flush();
    expect(sent[0]?.events[0]).toMatchObject({ page: "/" });
  });

  it("works when storage is blocked and when beacons are unavailable", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    Object.defineProperty(navigator, "sendBeacon", { configurable: true, value: undefined });
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    expect(() => load()).not.toThrow();
    click();
    expect(() => flush()).not.toThrow();
    expect(fetchSpy).toHaveBeenCalledOnce();
    expect(fetchSpy.mock.calls[0]?.[1]).toMatchObject({ method: "POST", mode: "no-cors", keepalive: true });
  });

  it("reports again every 10 seconds while the visitor is active, and not when idle", () => {
    load();
    click();
    vi.advanceTimersByTime(10_000);
    expect(sent).toHaveLength(1);
    vi.advanceTimersByTime(30_000);
    expect(sent).toHaveLength(1);
  });

  it("counts only the fields that were changed, so tabbing through a form is not filling it", () => {
    document.body.innerHTML = `<form id="f"><input id="a"><input id="b"><input id="c"><input id="d"><input id="e"></form>`;
    load();
    for (const id of ["a", "b", "c", "d", "e"]) document.getElementById(id)?.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
    document.getElementById("f")?.dispatchEvent(new Event("submit", { bubbles: true }));
    expect(sent[0]?.events[0]).toMatchObject({ form_fields: 0, autofill: false });
  });
});

