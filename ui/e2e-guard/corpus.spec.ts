// Guard G2 replay corpus: scripted and human-like sessions driven through real Chromium against the real
// guard.js. The browser reports are collected as-is (no server) into e2e-guard/out/corpus.json; the Python
// report (scripts/guard_replay_report.py) feeds them to the real rules and prints the measured rates.
//
// Honest limits: the "humans" here are simulations of people, not people. Time is simulated with page.clock so
// a 3-second pause costs nothing; the events themselves (pointer moves, clicks, key presses) are real browser events.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { test, type Browser, type Page } from "@playwright/test";

const JS = readFileSync(resolve(process.cwd(), "../llmops_server/guard/guard.js"), "utf-8");
const SESSIONS = Number(process.env.GUARD_SESSIONS ?? 30);
const FIELDS = 8;

type Kind = "bot" | "human";
interface Profile {
  name: string;
  kind: Kind;
  about: string;
  touch?: boolean;
  realTime?: boolean; // no fake clock: real page loads, as fast as the browser goes
  run: (s: Session) => Promise<void>;
}

function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

class Session {
  constructor(
    readonly page: Page,
    readonly rand: () => number,
    readonly real: boolean,
  ) {}
  between = (a: number, b: number) => a + (b - a) * this.rand();
  pick = (a: number, b: number) => Math.floor(this.between(a, b + 1));
  async wait(ms: number) {
    if (this.real) await this.page.waitForTimeout(ms);
    else await this.page.clock.runFor(ms);
  }
  open = (path: string) => this.page.goto(`http://guard.test${path}`);
  async moveTo(x: number, y: number) {
    await this.page.mouse.move(x, y, { steps: this.pick(3, 8) });
  }
  button = () => [30 + 120 * this.pick(0, 2), 30] as const;
  async clickOnce(human: boolean) {
    const [x, y] = this.button();
    if (human) await this.moveTo(x, y);
    await this.page.mouse.click(x, y);
  }
  async type(text: string, lo = 60, hi = 180) {
    for (const ch of text) {
      await this.page.keyboard.type(ch);
      await this.wait(this.between(lo, hi));
    }
  }
  fieldAt = (i: number) => [60, 110 + i * 40] as const;
  async fillByTyping() {
    for (let i = 0; i < FIELDS; i++) {
      const [x, y] = this.fieldAt(i);
      await this.moveTo(x, y);
      await this.page.mouse.click(x, y);
      await this.wait(this.between(200, 700));
      await this.type("abcdef".slice(0, this.pick(3, 6)));
    }
    const [x, y] = this.fieldAt(FIELDS);
    await this.moveTo(x, y);
    await this.page.mouse.click(x, y);
  }
  flush = () => this.page.evaluate(() => window.dispatchEvent(new Event("pagehide")));
}

const clicksWith = async (s: Session, n: number, lo: number, hi: number, human: boolean) => {
  for (let i = 0; i < n; i++) {
    await s.clickOnce(human);
    await s.wait(s.between(lo, hi));
  }
};

const PROFILES: Profile[] = [
  // ---- scripted visitors: we want them noticed ----
  {
    name: "script-fast-clicks",
    kind: "bot",
    about: "Playwright mouse.click in a loop, 15-70 ms apart (real, trusted events)",
    run: async (s) => {
      await s.open("/shop");
      await clicksWith(s, s.pick(12, 25), 15, 70, false);
    },
  },
  {
    name: "script-synthetic-clicks",
    kind: "bot",
    about: "element.dispatchEvent(new MouseEvent('click')) in a loop, 20-80 ms apart (script-made events)",
    run: async (s) => {
      await s.open("/shop");
      for (let i = 0; i < s.pick(12, 20); i++) {
        await s.page.evaluate(() => document.getElementById("b1")?.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 1 })));
        await s.wait(s.between(20, 80));
      }
    },
  },
  {
    name: "script-page-crawler",
    kind: "bot",
    about: "page.goto through 36-50 pages as fast as they load (real time)",
    realTime: true,
    run: async (s) => {
      for (let i = 0; i < s.pick(36, 50); i++) await s.open(`/item/${i}`);
    },
  },
  {
    name: "script-instant-form",
    kind: "bot",
    about: "page.fill on every field, then submit (Playwright's own fill)",
    run: async (s) => {
      await s.open("/signup");
      for (let i = 0; i < FIELDS; i++) await s.page.fill(`#f${i}`, "value");
      await s.page.click("#go");
    },
  },
  {
    name: "script-set-values-form",
    kind: "bot",
    about: "sets input.value and fires a plain input event, then submits (common in scrapers)",
    run: async (s) => {
      await s.open("/signup");
      await s.page.evaluate((n) => {
        for (let i = 0; i < n; i++) {
          const el = document.getElementById(`f${i}`) as HTMLInputElement;
          el.focus();
          el.value = "value";
          el.dispatchEvent(new Event("input", { bubbles: true }));
        }
        (document.getElementById("go") as HTMLButtonElement).click();
      }, FIELDS);
    },
  },
  {
    name: "script-humanized",
    kind: "bot",
    about: "automation that adds human-like delays (0.5-2 s) and mouse paths: NOT detectable by design",
    run: async (s) => {
      await s.open("/shop");
      await clicksWith(s, s.pick(10, 18), 500, 2000, true);
    },
  },
  // ---- people: we must not bother them ----
  {
    name: "human-plain",
    kind: "human",
    about: "mouse user: 10-18 clicks 0.5-2.5 s apart, scrolls, then types a form by hand",
    run: async (s) => {
      await s.open("/shop");
      await s.page.mouse.wheel(0, 400);
      await clicksWith(s, s.pick(10, 18), 500, 2500, true);
      await s.open("/signup");
      await s.fillByTyping();
    },
  },
  {
    name: "human-power-user",
    kind: "human",
    about: "fast mouse user: 12-20 clicks 0.25-0.5 s apart",
    run: async (s) => {
      await s.open("/shop");
      await clicksWith(s, s.pick(12, 20), 250, 500, true);
    },
  },
  {
    name: "human-double-clicker",
    kind: "human",
    about: "double-clicks everything: pairs 110-220 ms apart, 0.6-1.8 s between pairs",
    run: async (s) => {
      await s.open("/shop");
      for (let i = 0; i < s.pick(5, 8); i++) {
        await s.clickOnce(true);
        await s.wait(s.between(110, 220));
        await s.clickOnce(false);
        await s.wait(s.between(600, 1800));
      }
    },
  },
  {
    name: "human-keyboard-only",
    kind: "human",
    about: "Tab and Enter/Space only, 40-200 ms per key (trusted keyboard events)",
    run: async (s) => {
      await s.open("/shop");
      for (let i = 0; i < s.pick(25, 40); i++) {
        await s.page.keyboard.press(s.rand() < 0.4 ? "Tab" : s.rand() < 0.5 ? "Enter" : "Space");
        await s.wait(s.between(40, 200));
      }
    },
  },
  {
    name: "human-screen-reader",
    kind: "human",
    about: "assistive technology activating controls: element.click() with no pointer, 30-120 ms apart",
    run: async (s) => {
      await s.open("/shop");
      for (let i = 0; i < s.pick(15, 30); i++) {
        await s.page.evaluate((k) => document.getElementById(`b${k}`)?.click(), s.pick(1, 3));
        await s.wait(s.between(30, 120));
      }
    },
  },
  {
    name: "human-autofill",
    kind: "human",
    about: "browser autofill: every field replaced at once (insertReplacementText), submit within 0.3 s",
    run: async (s) => {
      await s.open("/signup");
      await s.page.evaluate((n) => {
        for (let i = 0; i < n; i++) {
          const el = document.getElementById(`f${i}`) as HTMLInputElement;
          el.focus();
          el.value = "autofilled";
          el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertReplacementText" }));
        }
      }, FIELDS);
      await s.wait(s.between(100, 300));
      await s.page.click("#go");
    },
  },
  {
    name: "human-password-manager",
    kind: "human",
    about: "password manager: sets values and fires a plain input event (no inputType), submits at once",
    run: async (s) => {
      await s.open("/signup");
      await s.page.evaluate((n) => {
        for (let i = 0; i < n; i++) {
          const el = document.getElementById(`f${i}`) as HTMLInputElement;
          el.focus();
          el.value = "stored";
          el.dispatchEvent(new Event("input", { bubbles: true }));
        }
      }, FIELDS);
      await s.page.click("#go");
    },
  },
  {
    name: "human-touch",
    kind: "human",
    about: "phone user: 10-16 taps 0.12-0.45 s apart",
    touch: true,
    run: async (s) => {
      await s.open("/shop");
      for (let i = 0; i < s.pick(10, 16); i++) {
        const [x, y] = s.button();
        await s.page.touchscreen.tap(x, y);
        await s.wait(s.between(120, 450));
      }
    },
  },
  {
    name: "human-reader",
    kind: "human",
    about: "reads: 6-10 pages 3-9 s apart",
    run: async (s) => {
      for (let i = 0; i < s.pick(6, 10); i++) {
        await s.open(`/article/${i}`);
        await s.page.mouse.wheel(0, 300);
        await s.wait(s.between(3000, 9000));
      }
    },
  },
  {
    name: "human-busy-browser",
    kind: "human",
    about: "heavy user: 12-20 page loads 1.5-5 s apart, clicks 0.3-0.9 s apart on each",
    run: async (s) => {
      for (let i = 0; i < s.pick(12, 20); i++) {
        await s.open(`/item/${i}`);
        await clicksWith(s, s.pick(1, 3), 300, 900, true);
        await s.wait(s.between(1500, 5000));
      }
    },
  },
];

const PAGE = (path: string) => `<!doctype html><html><body style="margin:0;height:3000px">
<button id="b1" style="position:absolute;left:0;top:0;width:100px;height:60px">One</button>
<button id="b2" style="position:absolute;left:120px;top:0;width:100px;height:60px">Two</button>
<button id="b3" style="position:absolute;left:240px;top:0;width:100px;height:60px">Three</button>
<form id="form" onsubmit="return false" style="position:absolute;left:0;top:100px">
${Array.from({ length: FIELDS }, (_, i) => `<div style="height:40px"><input id="f${i}" name="f${i}" style="margin-left:40px;width:200px"></div>`).join("")}
<button id="go" type="submit" style="margin-left:40px;width:100px;height:36px">Send</button></form>
<p>${path}</p>
<script src="http://guard.test/guard.js" data-service="corpus" data-env="ci" data-key="corpus-key" defer></script>
</body></html>`;

async function runSession(browser: Browser, profile: Profile, seed: number) {
  const context = await browser.newContext({
    hasTouch: profile.touch ?? false,
    isMobile: profile.touch ?? false,
    viewport: profile.touch ? { width: 390, height: 800 } : { width: 1280, height: 800 },
  });
  const page = await context.newPage();
  const events: unknown[] = [];
  await context.route("http://guard.test/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/guard.js") return route.fulfill({ contentType: "application/javascript", body: JS });
    if (url.pathname === "/v1/ingest") {
      try {
        events.push(...JSON.parse(route.request().postData() ?? "[]"));
      } catch {
        // a malformed report would show up as a missing event
      }
      return route.fulfill({ status: 202, contentType: "application/json", body: "{}" });
    }
    return route.fulfill({ contentType: "text/html", body: PAGE(url.pathname) });
  });
  if (!profile.realTime) await page.clock.install({ time: new Date("2025-10-10T10:00:00Z") });
  const session = new Session(page, seeded(seed), Boolean(profile.realTime));
  await profile.run(session);
  await session.flush();
  await page.waitForTimeout(40);
  await context.close();
  return events;
}

// One test per profile so each gets its own timeout (a single test for all 480 sessions ran past 10 min on slow
// CI runners). Serial: a failed profile skips the rest, and the corpus is only written when every profile ran.
test.describe.configure({ mode: "serial" });
const out: Record<string, unknown> = {};

for (const [pi, profile] of PROFILES.entries()) {
  test(`record ${profile.name}`, async ({ browser }) => {
    const sessions: unknown[][] = [];
    for (let i = 0; i < SESSIONS; i++) sessions.push(await runSession(browser, profile, 1000 * (pi + 1) + i));
    const empty = sessions.filter((e) => e.length === 0).length;
    console.log(`${profile.name}: ${sessions.length} sessions, ${empty} without a report`);
    out[profile.name] = { kind: profile.kind, about: profile.about, sessions };
  });
}

test.afterAll(() => {
  if (Object.keys(out).length !== PROFILES.length) return;
  mkdirSync("e2e-guard/out", { recursive: true });
  writeFileSync("e2e-guard/out/corpus.json", JSON.stringify({ sessions_per_profile: SESSIONS, profiles: out }));
});
