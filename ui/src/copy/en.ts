// Every user-facing string lives here (docs/PRODUCT_UX.md Sections 7-8).
// `npm run lint:copy` rejects banned jargon in this file, except under `details` and `advanced`.

export type RangeKey = "1h" | "6h" | "24h" | "7d";

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);
const count = (n: number) => n.toLocaleString("en-US");

function ago(minutes: number): string {
  if (minutes < 90) return `${count(minutes)} ${plural(minutes, "minute", "minutes")}`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${count(hours)} hours`;
  const days = Math.round(hours / 24);
  return `${count(days)} days`;
}

export const en = {
  product: "llmops",
  shell: {
    skip: "Skip to content",
    nav: "Main",
    more: "More",
    moreClose: "Close menu",
    app: "App",
    environment: "Environment",
    range: "Time range",
    ranges: { "1h": "Last hour", "6h": "Last 6 hours", "24h": "Last 24 hours", "7d": "Last 7 days" },
    themeToDark: "Use dark theme",
    themeToLight: "Use light theme",
    attentionBadge: (n: number) => `${count(n)} ${plural(n, "item needs", "items need")} your attention`,
  },
  nav: {
    overview: "Overview",
    attention: "Needs attention",
    requests: "Requests",
    ai: "AI usage",
    quality: "Quality",
    setup: "Setup",
    advanced: "Advanced",
    attentionShort: "Attention", // bottom tab bar on phones, where space is tight
  },
  status: {
    ok: "Healthy",
    attention: "Needs attention",
    critical: "Problem now",
    silent: "Quiet",
    no_data: "Not set up",
  },
  questions: {
    overview: "Is my app OK right now?",
    attention: "What should I fix first?",
    requests: "Which requests failed or were slow?",
    story: "What happened in this request?",
    ai: "Where do my time and money go?",
    quality: "Did my last change make answers better or worse?",
    setup: "Is my app connected?",
    advanced: "Tools for experts",
  },
  inRange: {
    "1h": "the last hour",
    "6h": "the last 6 hours",
    "24h": "the last 24 hours",
    "7d": "the last 7 days",
  } satisfies Record<RangeKey, string>,
  verdict: {
    ok: {
      headline: "Everything looks healthy.",
      detail: (app: string, n: number, range: string) =>
        `${app} handled ${count(n)} ${plural(n, "request", "requests")} in ${range}. Nothing needs you.`,
    },
    attention: {
      headline: (n: number) =>
        `${count(n)} ${plural(n, "thing needs", "things need")} your attention.`,
      detail: (title: string) => `Most urgent: ${title}`,
    },
    critical: {
      headline: (app: string) => `${app} is having a problem right now.`,
    },
    silent: {
      headline: (app: string, minutes: number) => `${app} went quiet ${ago(minutes)} ago.`,
      detail: (time: string) =>
        `No requests have arrived since ${time}. This can mean it is down, or that the toolkit stopped sending data.`,
    },
    noData: {
      headline: (app: string) => `We haven't heard from ${app} yet.`,
      detail: "Finish setup to see your data.",
      action: "Open setup",
    },
  },
  building: {
    body: "This screen is being built. It arrives in a coming update and will answer this question with your own data.",
    action: "Open overview",
    // Setup has no overview to go back to on a fresh install, so it gives the next steps instead.
    setupBody:
      "This step-by-step guide is being built. Until it arrives: run llmops init in your project folder. It prints the two lines to add to your app. Then run llmops doctor to check that data arrives.",
  },
  states: {
    loading: "Loading",
    unreachable: (url: string) =>
      `Can't reach the llmops server at ${url}. Check that it is running: llmops doctor.`,
    failed: (message: string) => `The llmops server answered with a problem: ${message}`,
    retry: "Try again",
    notFound: "There is nothing at this address.",
    notFoundBody: "The link may be old, or the app may have a different name now.",
    notFoundAction: "Open overview",
  },
  demo: {
    label: "Demo data",
    note: "Sample data, not a real app.",
    scenarios: {
      healthy: "Healthy app",
      degraded: "Something is failing",
      "cost-spike": "AI spend jumped",
      "quality-regression": "Answers got worse",
      silent: "App went quiet",
      empty: "Not set up yet",
      error: "Server unreachable",
    },
  },
  details: {},
  advanced: {},
};
