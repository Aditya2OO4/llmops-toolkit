# Product and UX - what we are really building

This file is the product brief for the UI. When a design choice is unclear,
the principles in Section 3 decide. They outrank taste, trends and
"how Grafana does it".

## 0. Owner's intent (his words, lightly cleaned - read before everything else)

> "It just looks like a wrapper around Grafana, which is nothing. Professionals use Grafana and know how everything works,
> in and out. Someone new is scared of all those tabs and so many things, and gets overwhelmed. My idea is to make this as
> simple as possible, with our own unique UI and UX."

What this means in practice
- **The wrapper test.** If a screen could be rebuilt by embedding Grafana panels, it fails. The value is the answers
  (the insights engine in `docs/INSIGHTS.md`), the plain language, and the guided flow. Never embed Grafana in the main UI.
- **Simple means fewer things and clearer words, not fewer capabilities.** Depth lives one click away in "Details" and on Advanced.
- **Overwhelm is the enemy.** Few tabs, few numbers, one question per screen. When unsure, remove something.
- **Unique means ours.** One memorable element (the Pulse), a calm identity, plain-English copy. Not a re-skinned dashboard.

## 1. Positioning (read this twice)

Grafana, Datadog and similar tools answer: **"show me any metric I can think of."**
Professionals love that because they already know what to ask. A newcomer does
not. They see 30 panels, tabs, query editors and units, feel lost, and close
the tab.

llmops answers four questions, in plain words, and nothing else:

1. **Is my app OK right now?**
2. **What should I fix first?**
3. **Where do my time and money go?**
4. **Did my last change make the answers better or worse?**

We do not compete on flexibility. We compete on **time to understanding**:
a stranger should know the state of their app within 5 seconds of opening it,
and know what to do about a problem within 60 seconds.

Professionals are not blocked: an "Advanced" page links to Grafana and the raw
metrics endpoint (Grafana keeps running as it does today; see `docs/UI_ARCHITECTURE.md`).

## 2. Users

| User | Who | What they know | What they need |
|---|---|---|---|
| **First-timer (design for this one)** | student, junior or solo developer who just shipped their first LLM feature | Python, FastAPI. Not: percentiles, spans, PromQL, labels | to see if it works, and what to do when it does not |
| **Pro in a hurry** | engineer on a small team | all of it | fast triage, then an exit to deeper tools |

Design every screen for the first-timer. The pro gets: keyboard navigation,
the "Details" disclosure on every screen, and the Advanced page.

## 3. Principles (hard rules; cite them by number in reviews)

- **P1 Answer first.** Every screen opens with one sentence that answers its question, then shows the evidence.
- **P2 One question per screen.** The screen title IS the question ("Is my app OK right now?"). Anything that does not help answer it goes behind "Details".
- **P3 Plain words.** No jargon above the "Details" fold. Banned and preferred terms are in Section 8.
- **P4 Calm by default.** Amber and red appear only when the person can do something about it. A healthy app looks quiet.
- **P5 Every number has a comparison.** "0.8 s, usual is 0.7 s" is information; "0.8 s" is not.
- **P6 Every problem has a next step.** Say what to check, and link straight to the evidence.
- **P7 Three levels, one click apart.** Answer, then Evidence, then Raw details (and Advanced). Never bury the answer, never hide the raw data.
- **P8 No dead ends.** Loading, empty, error and "not set up yet" states tell the person exactly what to do next.
- **P9 Fast first run.** From `pip install` to seeing their own data in under 5 minutes, with live detection of the first event.
- **P10 Honest about uncertainty.** Flags come from simple rules on recent data; say so, and show the numbers behind each flag. Approximate values (percentiles from buckets) are marked with "about".

## 4. The signature element: the Pulse

One memorable thing, everything else stays quiet.

The **Pulse** is a row of 60 thin vertical ticks across the top of the Overview,
one per minute for the last hour.
- Height = request volume that minute (relative to the busiest minute shown).
- Color = health of that minute: ink (normal), amber (slow), red (failing).
  Failing minutes also get a small dot under the tick so color is never the only signal.
- A missing tick (a gap) = silence: no requests arrived.
- The newest tick animates in once. Respect `prefers-reduced-motion`.
- It has a text equivalent for screen readers: "Last hour: 58 normal minutes, 2 failing, 0 silent."

Its job: you can feel whether the app is alive without reading anything.
It appears on Overview and, smaller, in the app switcher. Do not reuse it as decoration elsewhere.

## 5. Screens

Navigation (left rail on desktop, bottom tab bar on mobile): **Overview**,
**Needs attention** (with a count badge), **Requests**, **AI usage**,
**Quality**, **Setup**. Below, separated: **Advanced**.
Top of every page: app switcher (the word is "App", never "service"), and a
range switcher: Last hour, Last 24 hours, Last 7 days (default Last 24 hours).
App, environment and range live in the URL so any view can be shared.

### 5.1 Overview - "Is my app OK right now?"  (`/apps/:app`)

```
 my-app  v    local v                         Last hour | Last 24 hours | Last 7 days
 ------------------------------------------------------------------------------------
  Everything looks healthy.                       <- the verdict (largest text on screen)
  my-app handled 1,240 requests in the last 24 hours. Nothing needs you.

  | | ||| |||| ||||||| ||||| |||| |||||||| |||| ||| ||||| |||| || | |||  <- the Pulse

  Reliability           Speed                   AI spend               Answer quality
  99.2%                 0.8 s                   $1.42                  87 / 100
  of requests worked    a typical request       about $0.004 per       last quality check
  Up 0.3% from          Slowest 1 in 20 takes   request                Down 2 from
  yesterday             3.1 s. Usual: 2.9 s     Usual: $1.10 per day   the previous version

  Needs attention (2)                                         See all
   Needs action   8 of every 100 requests to /apply are failing
   Worth a look   Your AI spend is 2.4 times higher than usual

  Recent changes
   Today 14:02   Prompt version v4 started being used
```
- Four vitals, open blocks (no boxed cards), max four numbers above the fold.
- Reliability, Speed, AI spend, Answer quality. If quality is not measured yet, that block says
  "Not measured yet" with a button "Set up a quality check" (links to docs), never a fake number.
- Verdict levels and wording: see Section 7.

### 5.2 Needs attention - "What should I fix first?"  (`/apps/:app/attention`)
List sorted by severity then recency. Each item:
- severity word: **Needs action**, **Worth a look**, **FYI** (words plus icon plus color)
- title (one sentence, with numbers), when it started
- "Why it matters" (one sentence) and "What to check" (2-3 specific bullets)
- evidence chips that link to example requests, logs or the AI usage screen
- "How we decided" disclosure (rule id, numbers, baseline window) - P10
- actions: **Snooze for 24 hours**. Resolved items move to a "Resolved" tab automatically.
Insight rules and wording live in `docs/INSIGHTS.md`.

### 5.3 Requests - "Which requests failed or were slow?"  (`/apps/:app/requests`)
Tabs: **Failed**, **Slowest**, **Recent**. Row: time, what ("POST /apply"), how long, outcome, AI cost.
Click opens the request story.

### 5.4 Request story - "What happened in this request?"  (`/requests/:traceId`)
```
  This request took 2.4 s. About 2.1 s of that was waiting for the AI model (groq, llama-3.3-70b).

  0.0 s   Your app received the request             POST /apply
  0.1 s   Looked something up in the database       0.03 s
  0.2 s   Asked the AI model                        2.1 s   812 tokens in, 240 out, $0.0004
  2.3 s   Started a background job                  score_resume
  2.4 s   Sent the response                         200 OK
  Logs from this request (3)
  Details  (raw spans, ids)
```
Step names come from the glossary (Section 8). Bars show the share of total time; the widest bar gets the emphasis.
Logs appear inline at the moment they happened.

### 5.5 AI usage - "Where do my time and money go?"  (`/apps/:app/ai`)
Cost today with a comparison; cost over time (with markers where the prompt version changed);
simple ranked bar lists: by model and by prompt version (calls, cost, typical speed, failures);
"Most expensive requests". No tables wider than 5 columns.

### 5.6 Quality - "Did my last change make answers better or worse?"  (`/apps/:app/quality`)
Pick two prompt versions (default: newest vs previous). For each check show before and after as
0-100 with a plain verdict (Better / Same / Worse) and the size of the change. Below: "Cases that got worse" - click to see
the case id, input and output when content capture is on. Evaluator names use friendly labels (Section 8).
Offline runs and live (sampled) scores are labelled differently: "Test run" vs "Live sample".

### 5.7 Setup - "Is my app connected?"  (`/setup`)  - see Section 6.

### 5.8 Advanced  (`/advanced`)
Plain list: open Grafana (only if it is reachable), raw metrics endpoint, API docs,
server version, component health. Short, no marketing.

### 5.9 App map - "How does my app work, and where do time and money go?"  (`/apps/:app/map`, shortcut `g m`)
Answer first: one sentence ("job-hunter has 7 steps. Most of the time goes to score_resume, which asks the AI model."). Then the steps as
a list, ranked by where time goes, each with what it is, how often it ran, how many failed, a typical time and its cost; a picture of the
steps and arrows is a second view of the same data. Choosing a step opens a panel with where it lives in the code (as last seen) and links
to its failed requests. The map is "based on what ran in the chosen range", never "your whole app". Details: docs/APP_MAP.md section 4.

## 6. First run (P9)

1. If no events have ever arrived, Overview redirects to Setup.
2. Setup shows three steps. Step 1: install (`pip install llmops-toolkit`). Step 2: paste two lines,
   with the server URL and API key already filled in; tabs for FastAPI, Celery, Plain Python.
   Step 3: **"Waiting for your first request..."** with a live indicator (poll `/api/v1/setup/status` every 2 s).
3. On the first event: "Connected. We saw 1 request from my-app." Primary button: **Open overview**.
4. If nothing arrives after 60 s, show checks: is the server reachable from the app, is the key correct, `llmops doctor`.
5. Overview with very little data shows what is known and says "Needs more traffic to compare with usual"
   instead of empty charts.

## 7. Voice and states

- Sentence case everywhere. Active voice. Plain verbs. No exclamation marks. No apologies in errors.
- A button names exactly what happens ("Snooze for 24 hours", "Copy snippet"). Same action, same name everywhere.
- Errors say what happened and what to do: "Can't reach the llmops server at http://localhost:8765. Check that it is running: `llmops doctor`."
- Empty states are invitations: "No failed requests in the last 24 hours."

Verdict wording (server returns the level; UI owns the text):
| Level | Headline | Detail |
|---|---|---|
| ok | Everything looks healthy. | {app} handled {n} requests in {range}. Nothing needs you. |
| attention | {n} thing(s) need your attention. | Most urgent: {top insight title} |
| critical | {app} is having a problem right now. | {top insight title} |
| silent | {app} went quiet {m} minutes ago. | No requests have arrived since {time}. This can mean it is down, or that the toolkit stopped sending data. |
| no_data | We haven't heard from {app} yet. | Finish setup to see your data. (button: Open setup) |

## 8. Glossary: say this, not that  (also enforced by `npm run lint:copy`)

| Never above the fold | Say instead |
|---|---|
| error rate | "{x} of every 100 requests failed" or "{x}% of requests worked" |
| latency, p50 | "a typical request takes" |
| p95 / p99 | "the slowest 1 in 20 requests take" / "the slowest 1 in 100" |
| throughput, RPS | "requests per minute" |
| trace | "request story" (screen), "request" (item) |
| span | "step" |
| node, edge, call graph, dependency | "step", "arrow", "how your app works" |
| self time, exclusive time | "time spent in this step itself" |
| code location, stack frame | "where it lives in your code" |
| tokens | "words the AI read and wrote (tokens)" first mention, then "tokens" |
| TTFT | "time until the AI started answering" |
| cost per call | "about $0.004 per request" |
| service | "app" |
| env | "environment" (local, staging, production) |
| faithfulness | "Sticks to the sources" |
| relevance | "Answers the question" |
| citation_present | "Cites its sources" |
| valid_json | "Returns valid data" |
| recall_at_k | "Finds the right documents" |
| baseline | "usual" |
| anomaly | "unusual" |
| histogram, label, series, scrape, PromQL, OTLP | never shown outside Advanced |

Span kind to step name: http_server "Your app received the request"; db "Looked something up in the database";
redis "Used the cache or queue"; http_client "Called another service"; llm "Asked the AI model";
task "Ran a background job"; internal uses the span name as written.

Technical terms are allowed inside the "Details" disclosure and on Advanced.

## 9. What we will never build (scope guard)

- A dashboard builder, panel editor or query language.
- A free-form metric explorer in the main UI (that is what Advanced and Grafana are for).
- Pages with more than 4 headline numbers above the fold.
- Alert-rule configuration forms in v1 (insights are automatic; thresholds live in `insights.yaml`).
- Decorative charts. Every chart must answer its screen's question.

## 10. How we know it works

- **5-second test:** after 5 seconds on any screen, a stranger can state its answer. Reviewers record this per screen in `docs/ui-review/<phase>.md`.
- **Five tasks for a human tester** (the owner can run this on the public demo with 3 friends, no setup):
  1. Is the app healthy? 2. What is the most urgent problem? 3. Why was this request slow?
  4. How much did the AI cost today? 5. Did prompt v4 help or hurt?
  Success = each answered correctly within 60 seconds without help.
- Every screen is built and screenshot against fixtures: healthy, degraded, cost-spike, quality-regression, silent, empty, error.
