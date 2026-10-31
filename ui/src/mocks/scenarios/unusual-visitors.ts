import { healthy } from "./healthy";
import { appInsights, insight, type Scenario } from "./lib";

const APP = "job-hunter";
const ENV = "production";
const SCRIPTED = "c_9f3a1b2c4d5e";
const PROBER = "c_5d4c3b2a1f0e";
const CRAWLER = "c_0a1b2c3d4e5f";

// Healthy traffic plus three Guard findings (docs/GUARD.md). Wording is what the rules write
// (tests/test_guard.py); nothing here says "bot" because no visitor declared itself as one.
export function unusualVisitors(now: number): Scenario {
  const base = healthy(now);
  if (base.kind !== "data") return base;
  const { data } = base;
  const spike = insight(now, APP, ENV, {
    id: "ins_guard_spike",
    rule_id: "GUARD-001",
    severity: "look",
    startedMinAgo: 7,
    title: "One visitor is sending many more requests than usual",
    why_it_matters: "It may be a script or an automated assistant. Nothing was blocked.",
    what_to_check: [
      "See what this visitor opened",
      "If it is you or a tool you use, choose Ignore this client",
      "If it reached a private page, check who should have access",
    ],
    numbers: { requests: 412, window_min: 5, per_minute: 82.4, usual_per_minute: 2 },
    links: [{ kind: "requests", label: "See this visitor's requests", query: { tab: "recent", client: SCRIPTED } }],
    how_decided:
      "This visitor sent 412 requests in 5 minutes, about 82.4 a minute. Compared with the usual visitor's rate (2.0 a minute) that is 41 times more. We flag at least 100 requests. We cannot tell if it is a person, a script, or an AI assistant.",
  });
  const admin = insight(now, APP, ENV, {
    id: "ins_guard_admin",
    rule_id: "GUARD-002",
    severity: "action",
    startedMinAgo: 4,
    title: "A visitor reached /admin/users, a page that is usually private",
    why_it_matters: "If this was not you or your team, private data may have been seen. Nothing was blocked.",
    what_to_check: [
      "Check who should have access to /admin/users",
      "See what this visitor opened",
      "If it is you or a tool you use, choose Ignore this client, or Mark as expected if this page is meant to be open",
    ],
    numbers: { requests: 3, window_min: 15 },
    links: [
      { kind: "requests", label: "See this visitor's requests", query: { tab: "recent", client: PROBER, route: "/admin/users" } },
    ],
    how_decided:
      "/admin/users answered this visitor successfully 3 times in the last 15 minutes. We did not see this visitor there in the previous 7 days and /admin/users is on your list of private pages.",
  });
  const declared = insight(now, APP, ENV, {
    id: "ins_guard_declared",
    rule_id: "GUARD-003",
    severity: "fyi",
    startedMinAgo: 95,
    title: "GPTBot visited 38 times in the last 24 hours",
    why_it_matters: "It says it is OpenAI's web crawler. Some apps welcome that, others do not. Nothing was blocked.",
    what_to_check: ["See which pages it opened", "If it is you or a tool you use, choose Ignore this client, if you are happy with it visiting"],
    numbers: { requests: 38, visitors: 1, window_h: 24 },
    links: [{ kind: "requests", label: "See this visitor's requests", query: { tab: "recent", client: CRAWLER } }],
    how_decided:
      "Its user-agent says 'GPTBot' (OpenAI's web crawler). It sent 38 requests in the last 24 hours. We take a client's word for who it is; we did not verify it.",
  });
  const summary = data.summaries[APP];
  const lists = data.insights[APP];
  if (!summary || !lists) return base;
  summary.verdict = { level: "attention", top_insight_id: admin.id, silent_minutes: null };
  summary.insights = [admin, spike, declared];
  data.apps = { ...data.apps, items: data.apps.items.map((a) => (a.app === APP ? { ...a, state: "attention" } : a)) };
  data.insights[APP] = appInsights([admin, spike, declared], lists.resolved);
  return base;
}
