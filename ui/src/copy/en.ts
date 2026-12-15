// Every user-facing string lives here (docs/PRODUCT_UX.md Sections 7-8).
// `npm run lint:copy` rejects banned jargon in this file, except under `details` and `advanced`.

export type RangeKey = "1h" | "6h" | "24h" | "7d";

const plural = (n: number, one: string, many: string) => (n === 1 ? one : many);
const count = (n: number) => n.toLocaleString("en-US");
const listOf = (items: string[]) =>
  items.length <= 2 ? items.join(" and ") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;

function ago(minutes: number): string {
  if (minutes < 90) return `${count(minutes)} ${plural(minutes, "minute", "minutes")}`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${count(hours)} hours`;
  const days = Math.round(hours / 24);
  return `${count(days)} days`;
}

export const en = {
  product: "llmops",
  login: {
    question: "What is the password for this server?",
    answer: "Sign in to see your apps. The person who runs this llmops server set the password.",
    password: "Password",
    submit: "Sign in",
    busy: "Signing in...",
    wrong: "That password is not right. Check it and try again.",
    wait: "Too many tries. Wait a minute, then try again.",
    forgot: "Forgot it? On the server, run this to set a new one, then restart the server:",
    command: "llmops password",
    commandLabel: "Command to set a new password",
  },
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
    signOut: "Sign out",
    attentionBadge: (n: number) => `${count(n)} ${plural(n, "item needs", "items need")} your attention`,
  },
  nav: {
    overview: "Overview",
    attention: "Needs attention",
    requests: "Requests",
    map: "App map",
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
    alerts: "Will I hear about it when something is unusual?",
    requests: "Which requests failed or were slow?",
    story: "What happened in this request?",
    map: "How does my app work, and where do time and money go?",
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
  overview: {
    pulse: {
      label: "Requests per minute, last hour",
      summary: (c: { normal: number; slow: number; failing: number; silent: number }) =>
        `Last hour: ${count(c.normal)} normal ${plural(c.normal, "minute", "minutes")}` +
        (c.slow ? `, ${count(c.slow)} slow` : "") +
        `, ${count(c.failing)} failing, ${count(c.silent)} silent.`,
      legend: { normal: "Normal", slow: "Slow", failing: "Failing", silent: "Gap: no requests" },
      // shown while the pointer is on one minute of the Pulse
      tick: (when: string, requests: number, failed: number) =>
        requests === 0
          ? `${when}: no requests`
          : `${when}: ${count(requests)} ${plural(requests, "request", "requests")}` +
            (failed ? `, ${count(failed)} failed` : ""),
    },
    vitals: "Vital signs",
    about: "about",
    noUsual: "Needs more traffic to compare with usual.",
    since: {
      "1h": "the hour before",
      "6h": "the 6 hours before",
      "24h": "yesterday",
      "7d": "the week before",
    } satisfies Record<RangeKey, string>,
    per: { "1h": "per hour", "6h": "per 6 hours", "24h": "per day", "7d": "per week" } satisfies Record<RangeKey, string>,
    change: (diff: string, up: boolean, since: string) => `${up ? "Up" : "Down"} ${diff} from ${since}`,
    same: (since: string) => `Same as ${since}`,
    reliability: {
      title: "Reliability",
      caption: "of requests worked",
      none: "No requests yet",
      noneCaption: (range: string) => `in ${range}`,
    },
    speed: {
      title: "Speed",
      caption: "a typical request",
      slowest: (v: string) => `Slowest 1 in 20 takes ${v}.`,
      usual: (v: string) => `Usual: ${v}.`,
    },
    spend: {
      title: "AI spend",
      caption: (range: string) => `spent on AI in ${range}`,
      perRequest: (v: string) => `About ${v} per request.`,
      usual: (v: string, per: string) => `Usual: ${v} ${per}.`,
      none: (range: string) => `No AI calls in ${range}.`,
    },
    quality: {
      title: "Answer quality",
      outOf: "/ 100",
      caption: { test_run: "last test run", live_sample: "live sample of real answers" },
      change: (diff: number, up: boolean) => `${up ? "Up" : "Down"} ${count(diff)} from the previous version`,
      same: "Same as the previous version",
      first: "First check. Nothing to compare with yet.",
      none: "Not measured yet",
      noneBody: "Run a quality check to see how good the AI's answers are.",
      setUp: "Set up a quality check",
      compareVersions: "Compare versions",
    },
    attention: {
      title: (n: number) => (n ? `Needs attention (${count(n)})` : "Needs attention"),
      seeAll: "See all",
      empty: "Nothing needs your attention.",
      severity: { action: "Needs action", look: "Worth a look", fyi: "FYI" },
    },
    changes: {
      title: "Recent changes",
      empty: (range: string) => `No changes in ${range}.`,
    },
  },
  attention: {
    answer: {
      some: (n: number) => `${count(n)} ${plural(n, "thing needs", "things need")} your attention.`,
      start: (title: string) => `Start with: ${title}`,
      none: "Nothing needs your attention right now.",
      noneDetail: (app: string) => `We check ${app} every minute. Anything that needs you will show up here.`,
      snoozedDetail: (n: number) => `${count(n)} snoozed ${plural(n, "item", "items")} will show again later.`,
    },
    tabs: "Findings",
    tab: {
      open: (n: number) => (n ? `Open (${count(n)})` : "Open"),
      resolved: "Resolved",
    },
    started: (minutes: number) => `Started ${ago(minutes)} ago`,
    resolved: (minutes: number, lasted: number) => `Resolved ${ago(minutes)} ago, after ${ago(lasted)}`,
    why: "Why it matters",
    check: "What to check",
    evidence: "See the evidence",
    howDecided: "How we decided",
    howNote: (rule: string) => `Rule ${rule}. Flags come from simple rules on recent data, not from AI.`,
    numbers: "The numbers behind it",
    snooze: "Snooze for 24 hours",
    snoozing: "Snoozing",
    snoozeFailed: "Could not snooze it. Try again.",
    guard: {
      filter: "Unusual visitors",
      filterLabel: "Show only findings about unusual visitors",
      ignore: "Ignore this client",
      ignoring: "Ignoring",
      expected: "Mark as expected",
      failed: "Could not save that. Try again.",
      note: "Ignoring only stops these notices. Nothing is ever blocked.",
    },
    alertsLink: "Set up alerts",
    snoozedUntil: (time: string) => `Snoozed until ${time}. It shows again sooner if it gets worse.`,
    snoozedGroup: (n: number) => `Snoozed (${count(n)})`,
    noneOpen: "Problems that were fixed are on the Resolved tab.",
    noneResolved: "Nothing has been resolved in the last 90 days.",
    resolvedNote: "Problems move here by themselves once they stop for 10 minutes.",
  },
  alerts: {
    answer: {
      off: "Alerts are off. Unusual visitors only show up on the Needs attention page.",
      on: "Alerts are on. We will tell you when something unusual happens.",
      onDetail: "Messages go out about a minute after we notice. Nothing is ever blocked.",
      noWay: "Alerts are on, but there is nowhere to send them yet. Add a webhook or an email address.",
    },
    back: "Back to Needs attention",
    turnOn: "Send me alerts for this app",
    turnOnHelp: "Only things that start after you turn this on are sent. Older findings stay on the Needs attention page.",
    what: {
      title: "What to send",
      guard: "Only unusual visitors",
      all: "Every finding",
    },
    where: { title: "Where to send it" },
    webhook: {
      title: "Webhook address",
      help: "We send a small JSON message to this address. Slack, Teams and automation tools can receive it.",
      placeholder: "https://example.com/hooks/guard",
      saved: (hint: string) => `Saved: ${hint}. Leave this empty to keep it.`,
      remove: "Remove the webhook",
      secret: "Secret (optional)",
      secretHelp: "Used to sign each message so you can check it came from us.",
      secretSaved: "A secret is saved. Leave this empty to keep it.",
    },
    email: {
      title: "Email addresses",
      help: "Separate several addresses with commas. Up to five.",
      placeholder: "you@example.com",
      unavailable: "Email is not set up on this server yet. Ask whoever runs it to set the LLMOPS_SMTP_ settings.",
    },
    quiet: {
      title: "Quiet hours",
      turnOn: "Hold messages during quiet hours",
      from: "From",
      to: "Until",
      urgent: "Still send things that need action",
      help: "Held messages are sent together when quiet hours end.",
    },
    digest: {
      title: "Daily summary",
      help: "Low-priority notes are collected into one message a day.",
      at: "Send it at",
    },
    zone: { title: "Your time zone", offset: (hours: string) => `UTC${hours}` },
    hour: (h: number) => `${String(h).padStart(2, "0")}:00`,
    save: "Save",
    saving: "Saving",
    saved: "Saved.",
    saveFailed: "Could not save that. Check the details and try again.",
    test: "Send a test message",
    testing: "Sending",
    testOk: (where: string) => `The test message arrived at ${where}.`,
    testFailed: (where: string, why: string) => `The test message to ${where} did not work. ${why}`,
    testNone: "Add a webhook or an email address and save first.",
    channel: { webhook: "your webhook", email: "your email" },
    log: {
      title: "Recent messages",
      none: "Nothing has been sent yet.",
      ok: "Sent",
      failed: "Failed",
      kind: { immediate: "Right away", digest: "Daily summary", test: "Test" },
    },
    note: "Alerts only tell you. Nothing is ever blocked.",
    loadFailed: "Could not load the alert settings.",
  },
  requests: {
    tabs: "Which requests",
    tab: { failed: "Failed", slowest: "Slowest", recent: "Recent" },
    answer: {
      failed: (n: number, to: string, range: string) =>
        n
          ? `${count(n)} ${plural(n, "request", "requests")}${to} failed in ${range}.`
          : `No failed requests${to} in ${range}.`,
      slowest: (n: number, to: string, range: string, slowest: string) =>
        n ? `The slowest request${to} in ${range} took ${slowest}.` : `No requests${to} in ${range}.`,
      recent: (n: number, to: string, range: string) =>
        n ? `${count(n)} ${plural(n, "request", "requests")}${to} in ${range}.` : `No requests${to} in ${range}.`,
      to: (route: string) => ` to ${route}`,
      order: { failed: "Newest first.", slowest: "Slowest first.", recent: "Newest first." },
    },
    onlyRoute: (route: string) => `Showing requests to ${route} only.`,
    allRoutes: "Show all requests",
    seeRecent: "See recent requests",
    columns: { when: "When", what: "Request", took: "Took", result: "Result", cost: "AI cost" },
    worked: "Worked",
    failed: (status: number | null) => (status ? `Failed (${status})` : "Failed"),
    noAi: "No AI",
    more: "Show more",
    shown: (shown: number, total: number) => `Showing ${count(shown)} of ${count(total)}.`,
  },
  ai: {
    answer: {
      spent: (cost: string, range: string) => `You spent ${cost} on AI in ${range}.`,
      times: (ratio: string, usual: string) => `That is ${ratio} times the usual ${usual}.`,
      less: (usual: string) => `That is less than the usual ${usual}.`,
      bitMore: (usual: string) => `A bit more than the usual ${usual}.`,
      same: (usual: string) => `About the same as usual (${usual}).`,
      detail: (calls: number, per: string | null) =>
        `${count(calls)} AI ${plural(calls, "call", "calls")}${per ? `, about ${per} per request` : ""}.`,
      none: (range: string) => `No AI calls in ${range}.`,
      noneDetail: "When your app calls an AI model through lo.track_llm, its cost and speed show up here.",
    },
    chart: {
      title: "AI spend over time",
      per: { "1h": "per minute", "6h": "per 10 minutes", "24h": "per 30 minutes", "7d": "per 6 hours" } satisfies Record<RangeKey, string>,
      summary: (per: string, total: string, max: string, at: string) =>
        `AI spend ${per}. ${total} in total; the most was ${max}, at ${at}.`,
      usual: "Shaded: the usual range at this time of day",
      marker: (version: string) => `${version} started`,
      numbers: "See the numbers",
      time: "Time",
      spent: "Spent",
      usualCol: "Usual",
      usualRange: (low: string, high: string) => `${low} to ${high}`,
    },
    byModel: "By model",
    byVersion: "By prompt version",
    noVersion: "No prompt version",
    group: (calls: number, typical: string | null, failed: number) =>
      `${count(calls)} ${plural(calls, "call", "calls")}` +
      (typical ? `, typically about ${typical}` : "") +
      (failed ? `, ${count(failed)} failed` : ""),
    expensive: {
      title: "Most expensive requests",
      none: "No AI calls cost anything in this time range.",
      columns: { when: "When", what: "Request", model: "Model", cost: "AI cost" },
      notRequest: "Outside a request",
      calls: (n: number) => (n > 1 ? `${count(n)} AI calls` : ""),
    },
  },
  map: {
    answer: {
      steps: (app: string, n: number) => `${app} has ${count(n)} ${plural(n, "step", "steps")}.`,
      most: (title: string, what: string) => `Most of the time goes to ${title}${what ? `, which ${what}` : ""}.`,
      top: (title: string, what: string) => `The most time goes to ${title}${what ? `, which ${what}` : ""}.`,
      failing: (title: string, per100: number) => `${title} is failing: ${count(per100)} of every 100 calls failed.`,
      learning: "Still learning how your app works. The map gets clearer with more traffic.",
      basedOn: (range: string) => `Based on what ran in ${range}, not on all of your code.`,
    },
    what: {
      llm: "asks the AI model",
      db: "looks something up in the database",
      http_server: "answers requests",
      task: "runs in the background",
      http_client: "calls another app or website",
      redis: "uses the cache or queue",
      internal: "",
    } as Record<string, string>,
    list: {
      title: "Steps, most time first",
      ran: (n: number) => `ran ${count(n)} ${plural(n, "time", "times")}`,
      failed: (n: number) => `${count(n)} failed`,
      typical: (t: string) => `typically ${t}`,
      share: (pct: number) => `${pct}% of the time`,
      cost: (m: string) => `cost ${m}`,
      below: (m: string) => `about ${m} in the steps below`,
      entry: "Where work starts",
    },
    controls: {
      show: "Show",
      time: "Time",
      cost: "Cost",
      failures: "Failures",
      view: "View",
      picture: "Picture",
      list: "List",
    },
    picture: {
      title: "Your steps and what starts what",
      label: "Picture of how your app works",
      scroll: "Scrolls sideways. Use Tab to move between steps and the arrow keys to follow the arrows.",
      tooBig: (shown: number, total: number) => `The picture shows the ${count(shown)} most important of ${count(total)} steps.`,
      showList: "Show all steps as a list",
      numbers: "See the numbers",
      columns: { step: "Step", ran: "Ran", failed: "Failed", typical: "Typical time", cost: "Cost", share: "Share of time" },
      notFound: (range: string) => `That step has not run in ${range}.`,
    },
    panel: {
      close: "Close details",
      where: "Where it lives in your code",
      code: (fn: string, file: string, line: number) => `${fn} in ${file}, line ${line}`,
      seen: (when: string) => `As last seen ${when}. It can be out of date right after you change the file.`,
      noCode: "This step does not say where it lives. Update the llmops toolkit in your app to see it.",
      noCodeInside: "This step happens inside another step, so it has no place of its own in your code.",
      callers: "Called by",
      calls: "It calls",
      times: (n: number) => `${count(n)} ${plural(n, "time", "times")}`,
      before: "Before",
      beforeRan: (n: number) => `ran ${count(n)} ${plural(n, "time", "times")}`,
      beforeFailed: (per100: number) => `${count(per100)} of every 100 calls failed`,
      beforeTypical: (t: string) => `typically ${t}`,
      needsMore: "Needs more traffic to compare with usual.",
      lastFailure: (when: string, type: string | null) => `Last failed ${when}${type ? ` with ${type}` : ""}.`,
      openRequest: "Open that request",
      seeFailed: "See failed requests",
    },
    hints: {
      hidden: (n: number) => `${count(n)} more ${plural(n, "step is", "steps are")} not shown. The least important ones are left out.`,
      endpointsOnly: "Only your endpoints show so far. To see inside a request, wrap a piece of code in a step:",
      snippetLabel: "Example of a step",
      oldToolkit: "Update the llmops toolkit in your app to see where each step lives in your code.",
    },
    empty: {
      body: "Nothing to draw yet. Once your app handles a request, its steps show up here.",
      action: "Connect your app",
      none: (range: string) => `No steps ran in ${range}.`,
    },
  },
  quality: {
    kind: { test_run: "Test run", live_sample: "Live sample" },
    answer: {
      worse: (b: string, a: string) => `Prompt version ${b} made answers worse than ${a}.`,
      better: (b: string, a: string) => `Prompt version ${b} made answers better than ${a}.`,
      same: (b: string, a: string) => `Answers from ${b} are about as good as from ${a}.`,
      moved: (check: string, from: string, to: string, up: boolean, by: string) =>
        `"${check}" went from ${from} to ${to} (${up ? "up" : "down"} ${by}).`,
      rest: (n: number) =>
        n === 0 ? "" : ` The other ${n === 1 ? "check" : `${count(n)} checks`} stayed about the same.`,
      allSame: (n: number) => `${n === 1 ? "The check" : `All ${count(n)} checks`} stayed within 2 points.`,
      basis: (kind: string, cases: number) => `${kind} with ${count(cases)} ${plural(cases, "case", "cases")}`,
      compared: (a: string, b: string) => `Before: ${a}. After: ${b}.`,
      noChecks: "These two versions have no check in common, so they cannot be compared.",
    },
    none: "No quality checks yet.",
    noneBody: "Run a quality check on a set of test questions. Then this screen shows whether each prompt change made answers better or worse.",
    setUp: "Set up a quality check",
    one: (version: string, score: string) => `Only ${version} has been checked so far (${score} / 100).`,
    oneBody: "Run the quality check again after your next prompt change to see the two side by side.",
    pickSame: "Pick two different versions to compare.",
    picker: {
      before: "Before",
      after: "After",
      option: (version: string, kind: string, score: string) => `${version} - ${kind}, ${score} / 100`,
    },
    checks: {
      title: "Each check",
      columns: { check: "Check", before: "Before", after: "After", change: "Change", result: "Result" },
      verdict: { better: "Better", same: "Same", worse: "Worse" },
      outOf: "out of 100",
    },
    cases: {
      title: (n: number) => (n ? `Cases that got worse (${count(n)})` : "Cases that got worse"),
      none: "No test case got worse.",
      live: "Live samples score real answers, so single cases cannot be matched between versions.",
      row: (id: string, check: string, from: string, to: string) => `${id}: ${check}, ${from} to ${to}`,
      question: "Question",
      answer: "Answer",
      noContent: "The question and the answer were not saved. Set LLMOPS_CAPTURE_CONTENT=true in your app to see them here next time.",
      open: "See what happened in this case",
    },
  },
  story: {
    took: (time: string) => `This request took ${time}.`,
    failedAfter: (time: string, status: number | null) =>
      status ? `This request failed after ${time} with error ${status}.` : `This request failed after ${time}.`,
    waited: (time: string, share: string, model: string) =>
      `About ${time} of that (${share}) was waiting for the AI model (${model}).`,
    noAi: "It did not use the AI model.",
    words: (total: number, input: number, output: number, cost: string) =>
      `The AI read and wrote ${count(total)} words (tokens): ${count(input)} in, ${count(output)} out. It cost ${cost}.`,
    back: (app: string) => `All requests for ${app}`,
    steps: "Step by step",
    logCount: (n: number) =>
      n ? `Includes ${count(n)} ${plural(n, "log line", "log lines")} from this request, at the moment they were written.` : "",
    log: "Log",
    failedStep: "Failed",
    onMap: "See this step on the app map",
    onMapFor: (step: string) => `See this step on the app map: ${step}`,
    sent: "Sent the response",
    status: (status: number) => `Status ${status}`,
    details: "Details",
    notFoundAction: "Open overview",
  },
  setup: {
    badge: { waiting: "Waiting", late: "Needs a check", connected: "Connected" },
    answer: {
      waiting: "Not yet. Follow the three steps below.",
      waitingDetail: "This page checks every 2 seconds and changes by itself when your app connects.",
      late: "Not yet. Nothing has arrived in the last minute.",
      lateDetail: "Your app may not be sending data. The checks below find the usual causes.",
      connected: (apps: number) => (apps > 1 ? "Yes, your apps are connected." : "Yes, your app is connected."),
      connectedDetail: (apps: string[]) =>
        apps.length === 0
          ? "We are receiving data from your app."
          : `We are receiving data from ${listOf(apps)}.`,
      open: "Open overview",
    },
    steps: "Three steps to connect",
    stepsAgain: "Connect another app",
    install: {
      title: "Install the toolkit",
      body: "Run this in the same Python environment as your app.",
    },
    add: {
      title: "Add these lines where your app starts",
      body: "Change my-app to your app's name. It is the name this page will show.",
      tabs: "Kind of app",
      frameworks: { fastapi: "FastAPI", celery: "Celery", python: "Plain Python" },
      keyNote:
        "Rather not keep the key in your code? Set LLMOPS_URL and LLMOPS_API_KEY in your app's environment and leave them out of lo.init.",
      keyHidden: (hint: string) =>
        `For safety the full key is only shown on the computer the server runs on. Copy LLMOPS_API_KEY from the settings file next to the server (llmops creates it for you) into your app's settings. It starts and ends like this: ${hint}`,
      noKey:
        "This server has no API key set, so it turns all data away. llmops up creates one for you. If you start the server another way, give it LLMOPS_API_KEY, restart it, then reload this page.",
    },
    wait: {
      title: "Start your app and use it once",
      body: "Open a page or send one request. Data arrives here within a few seconds.",
      waiting: "Waiting for your first request...",
    },
    help: {
      title: "Things to check",
      reach: (url: string) =>
        `Your app can reach this server. From the machine your app runs on, open ${url}/healthz. It should say ok.`,
      key: (hint: string) => `Your app uses the right key. It starts and ends like this: ${hint}`,
      used: "Your app did something. Data is only sent when your app handles a request or runs a step.",
      doctor: "Still nothing? Run this in your project folder. It tests each of these for you:",
    },
    guard: {
      title: "Also watch how visitors click (optional)",
      body: "Paste this line into the pages you want to watch. Change my-app to your app's name. Guard can then notice visitors who click or open pages much faster than people do.",
      snippet: "Click tracking script",
      collected: "What it sends: how many milliseconds pass between clicks, how many clicks and key presses there were, how many pages were opened in the last minute, and how long a form took. That is all.",
      notCollected: "What it never sends: what anyone types, form values, where the mouse moved, or anything on the page. It does nothing for visitors who turned on Do Not Track or Global Privacy Control.",
      storage: "It keeps the times of the last page visits (numbers only) in the browser tab's session storage; that is gone when the tab closes.",
      pagesHint: "Page addresses with numbers, long codes or email addresses are shortened to :id. If a page name itself is private (such as /users/jane), add data-pages=\"users,cart\" to the line to name only those first parts, or data-page=\"/users/:name\" to send a fixed name for that page.",
      consent: "Depending on where your visitors live, you may need to tell them or ask first. This product cannot give legal advice.",
      behindProxy: "Is your app behind a load balancer or proxy? Start it with proxy headers on (uvicorn --proxy-headers), and give every copy of your app the same secret in LLMOPS_GUARD_SALT. Without these, many visitors can look like one, and one visitor like several.",
      off: "Not receiving click timing yet. Open a page that has the line above.",
      on: (n: number) => `Receiving click timing (${n} ${n === 1 ? "report" : "reports"} so far).`,
      rules: "These checks start switched off while we measure how often they are wrong. Ask whoever runs the server to set LLMOPS_GUARD_BROWSER_RULES=true to turn them on.",
    },
    copy: "Copy",
    copyLabel: (what: string) => `Copy: ${what}`,
    copied: "Copied",
    copyFailed: "Could not copy. Select the text and copy it yourself.",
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
      "unusual-visitors": "Unusual visitors",
      empty: "Not set up yet",
      error: "Server unreachable",
    },
  },
  details: {
    traceId: "Trace id",
    app: "App (service)",
    environment: "Environment (env)",
    rawSpans: (n: number) => `Raw spans (${n})`,
  },
  advanced: {
    answer: {
      ok: "Everything llmops needs is working.",
      problem: (parts: string) => `${parts} is not working.`,
      optional: "Grafana, Prometheus and Loki are not running. They are optional: the screens here work without them.",
    },
    parts: {
      title: "Parts of llmops",
      name: {
        database: "Database (PostgreSQL)",
        loki: "Loki (logs for Grafana)",
        prometheus: "Prometheus (metrics for Grafana)",
        grafana: "Grafana (dashboards)",
      },
      state: { ok: "Working", down: "Not working", not_running: "Not running", not_configured: "Not set up" },
      optional: "optional",
      start: "Start them with: llmops up --advanced",
      why: (detail: string) => `Reason: ${detail}`,
    },
    links: {
      title: "Open",
      grafana: "Grafana dashboards",
      metrics: "Raw metrics (Prometheus format)",
      api_docs: "API docs",
      newTab: "(opens in a new tab)",
    },
    server: {
      title: "This server",
      address: "Address",
      version: "Version",
    },
    keys: {
      title: "Keyboard shortcuts",
      intro: "Press g, then a letter:",
      list: [
        ["g o", "Overview"],
        ["g a", "Needs attention"],
        ["g r", "Requests"],
        ["g m", "App map"],
        ["g i", "AI usage"],
        ["g q", "Quality"],
        ["g n", "Alerts"],
      ] as [string, string][],
    },
  },
};
