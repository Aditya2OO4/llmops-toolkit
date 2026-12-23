# App Map - phase brief (track A, built after the Guard track)

Status: A0-A6 built and merged into main (CI green); A7 skipped by owner decision. E-1 and U-1 were approved on 2026-11-12. NOTE: migration numbers moved: `0007` is taken (review-1 F-011, `llm_calls` unique key), so A2's migration is `0008_app_map.py` and A7's is `0009`. Same rules as `docs/UI_PHASES.md`: one sub-step at a time, only "go" starts one,
every acceptance check is automated in CI and prints evidence, earlier gates keep running. Sub-steps are prefixed **A**.
Lines marked **(guess)** were not verified in the code; the named file must be checked first.

## 1. Product idea

Many people now build apps with AI help and no longer know what each piece of their code does.
The App Map is one screen that draws how the running app actually works:

- every **step** the app takes (a page it serves, a background job, a call to an AI model, a database lookup, a call to another service);
- which step starts which;
- where the time goes, where the money goes, and which step failed last;
- for each step: a plain name, what kind of thing it is, and the file and function it lives in.

"What ran" (this part, A0-A6) is built only from what the app really did while running, using data the toolkit already
collects. No setup beyond the two lines from Setup. A step that never ran is not on this view.

**Source code rule (owner decision 2026-12-20, replaces "never reads source code").** The SDK never reads, parses or sends
source code. The server reads source code only for the optional "All code" view ([Part 2](#part-2-all-code-the-code-map)),
and only when the person running the server sets `LLMOPS_CODE_MAP_ROOT` (off by default). Precisely:
- **What is read:** files ending in `.py` inside that folder (and its sub-folders, minus ignored ones), in binary read-only
  mode, parsed with Python's `ast`. Never imported, executed or compiled to bytecode. No other file type is opened (no
  `.env`, no config files). Links that point outside the folder are not followed.
- **What is returned:** names (modules, functions, classes, routes, task names, providers, libraries), file paths relative to
  that folder, line numbers, and the first line of a function's docstring (at most 200 characters, with keys and tokens masked).
  Never function bodies, other docstring lines, string values or absolute paths.
- **What is never stored or uploaded:** nothing from the scan is written to the database or to disk; the answer lives in
  memory for 30 seconds (a cache) and goes only to signed-in callers of the API (the same rules as every `/api/v1` route).
  Nothing is sent anywhere else. `llmops map scan` (CLI) prints the same JSON to the terminal and needs no server.
- The map can never change the app: the scanner has no write, delete or network code (tests check the source and the run).

## 2. Data model

### 2.1 What exists today (verified)
| Need | Already in `docs/EVENT_CONTRACT.md` v1.1? | Where |
|---|---|---|
| step identity inside one request | yes | span `trace_id`, `span_id`, `parent_id` |
| kind: endpoint / task / LLM call / DB / external call | yes, no change | span `kind`: `http_server`, `task`, `llm`, `db`, `http_client` (+ `redis`, `internal`) |
| a name | partly | span `name`: `"GET /items/{id}"` (fastapi.py:65), `"task <name>"` / `"publish <name>"` (celery.py), `"llm <key>"` (llm.py:130), SQL verb such as `"SELECT"` (sqlalchemy.py), `"GET <host>"` (httpx.py), or the text given to `lo.span("retrieve")` |
| time, failed or not | yes | span `duration_ms`, `status`, `attrs["error.type"]` |
| money | yes | `llm` event `cost_usd`, tokens, joined by `span_id` |
| function name, file, line | **no** | - |
| a human name ("what is this for") | **no** | - |

### 2.2 Contract amendment E-1: event contract v1.2 (additive, needs owner approval before A0)
Four **optional, reserved keys inside span `attrs`**. No new top-level field, no new event type, no new endpoint. Same method as the
G0 amendment that added `client.id` / `client.ua_family`.

| attrs key | Type | Meaning | Set by |
|---|---|---|---|
| `code.function` | string <=200 | module-qualified function, e.g. `examples.demo_app.pipeline.answer` | SDK, automatic |
| `code.file` | string <=200 | path **relative to the project root**, forward slashes, e.g. `examples/demo_app/pipeline.py` | SDK, automatic |
| `code.line` | int >=1 | first line of the function (or the line of the `with lo.span(...)`) | SDK, automatic |
| `step.label` | string <=80 | a human name written by the developer, e.g. `"Find matching documents"` | developer: `lo.span("retrieve", attrs={"step.label": "..."})` |

How the SDK finds them, with no source parsing and no stack walk:
- `http_server`: the matched route's endpoint function (`request.scope["route"].endpoint`) -> `__module__`, `__qualname__`, `__code__.co_filename`, `co_firstlineno`. **(guess: check how `instrumentation/fastapi.py` reads the route today.)**
- `task`: the Celery task's `run` function (`_prerun` in `instrumentation/celery.py` already has `task`).
- `llm`: the function wrapped by `@lo.track_llm`, read once at decoration time (zero cost per call).
- `lo.span(...)`: the caller's frame via `sys._getframe(1)` in `Span.__init__` (one frame, no traceback).
- `db`, `http_client`, `redis`: **not set**. Their caller is library code; they are placed on the map through their parent step.

Backward compatibility
- Old SDK, new server: the keys are missing; the server falls back to the names in 2.1. The map works, without file and function.
- New SDK, old server: `attrs` already accepts any key (unknown keys are stored as they are); nothing is rejected.
- `attrs` is limited to 32 keys and `sanitize_attrs` keeps the **first** 32 (`llmops_toolkit/_runtime.py:97`), so the SDK must put
  the reserved keys in first. User-supplied attrs with these names win (the developer can override a wrong guess).
- Public SDK API is unchanged: still `init`, `instrument_fastapi`, `instrument_celery`, `track_llm`, `span`. Labels use the existing `attrs=` argument.
- SDK version bump (minor) so `X-LLMOps-SDK` tells the server which apps can send code locations.
- `docs/METRICS.md`: **no change.** Step names never become Prometheus labels (they are high-cardinality).

### 2.3 Default privacy
- Never sent: source code, function bodies, arguments, return values, local variables, prompts, responses, SQL text
  (those stay behind the existing `LLMOPS_CAPTURE_CONTENT`, which the map does not use).
- Sent by default: function name, relative file path, line number. They go only to the person's own llmops server.
- File paths: relative to the project root (the working directory at `lo.init`). **Absolute paths are never sent**, so home folders and
  user names do not leak. A file outside the project root (installed packages, the standard library) sends no `code.*` keys at all.
- One new SDK setting, env only: `LLMOPS_CODE_LOCATION=relative | off` (default `relative`). `off` sends none of the three `code.*` keys.
- Docstrings are **not** sent in this design (owner question Q1).

### 2.4 Step identity (server side, one pure function `step_key(span row) -> (kind, key)`)
| kind | key | title shown | notes |
|---|---|---|---|
| `http_server` | `"<METHOD> <route template>"` | `GET /items/{id}` | route capped like `RouteCap` (rollups.py) |
| `task` | `attrs["celery.task"]`, else the name without `task ` / `publish ` | task name | a `publish X` span maps to the **same** step as `task X`: it adds the arrow from the caller, but no timing |
| `llm` | `code.function` if present, else `llm.provider` + `llm.model` | function name, model as detail | old SDK: one step per model |
| `http_client` | host part of the name | `api.example.com` | |
| `db`, `redis` | span name | `SELECT`, `load_item` | **(guess: confirm whether any `redis` spans are emitted; `redis_queue.py` looks like a poller only)** |
| `internal` | span name as written | the name, or `step.label` | spans carrying `eval.run_id` (eval/runner.py:138) are left out: test runs are not the running app |

`step_id` = `"st_"` + first 12 hex chars of sha1(`kind` + newline + `key`). At most **150 steps per app**; extras collapse into one
`other` step per kind (same idea as the 200-route cap). Identity is the *name*, not the file or line, so moving code does not split a step.

## 3. Server side

### 3.1 Storage: migration `0008_app_map.py` (additive; `0007` was used by review-1 F-011)
- `steps(service, env, step_id, kind, key, label, function, file, line, code_seen_at, first_seen, last_seen, last_error_ts,
  last_error_trace_id, last_error_type)` - one row per step; the newest values win. This row answers "last failure" with no scan.
- `step_rollups(service, env, bucket_ts, step_id, calls, errors, duration_ms_sum, h00..h12, cost_usd, input_tokens, output_tokens)` -
  **10-minute buckets**, histogram columns reuse `HTTP_BOUNDS_MS` (models_ui.py:18) so "typical" is computed the same way as elsewhere.
- `step_edges(service, env, bucket_ts, parent_step, child_step, calls, errors, duration_ms_sum, cost_usd)`.
- Retention `LLMOPS_RETENTION_MAP_DAYS`, default 15 (twice the longest range, for the "before" comparison), handled in `purge_ui`
  next to the `client_rollups` special case (retention.py:59).
- `models_ui.py` is at 212 lines: put these tables in a new `llmops_server/models_map.py` (300-line rule).

### 3.2 How the map is computed
**Nodes** are counted at ingest, in the same batched write as the existing rollups (`DbWriter.process`, db.py:72): for every span row that
was *actually inserted* (the dedupe at db.py:101-110 already guarantees a retried span is counted once), add `calls`, `errors`,
duration and bucket to `step_rollups`, and upsert `steps`. An `llm` event adds its `cost_usd` and tokens to the step of the span with
the same `span_id`.

**Edges** have one difficulty: a child span finishes, and is sent, *before* its parent. So an edge is recorded by whichever of the
two arrives second. For each newly inserted span S in a batch:
1. look for its parent among the batch and in `spans` by primary key `(trace_id, parent_id)`: if found, count edge parent -> S;
2. look for already stored children: `WHERE trace_id IN (...) AND parent_id IN (...)` (uses the primary-key prefix): count edge S -> child,
   skipping pairs already counted in step 1 inside the same batch.
Every pair is counted exactly once, with two indexed lookups per batch of up to 500 events. Arrows from a step to itself are never
recorded. A span whose parent never arrives (dropped on overflow) simply adds no arrow. The same applies to `llm` events for cost.
**(guess: `llm` span and `llm` event normally share a batch; verify in `instrumentation/llm.py` that they are emitted together.)**

**Derived at read time** (no extra storage):
- own time of a step = its duration sum minus the duration sum of its outgoing edges, never below 0 (parallel children can overlap);
- `cost_below_usd` = cost of the steps underneath, passed up along the edges in proportion to calls. Exact when a costly step has
  one caller; an estimate when it is shared, so it carries `"approx": true` (P10);
- `entry` = the step has calls with no parent (the places where work starts).

**Backfill:** `llmops_server/backfill.py` gains a map pass over raw `spans` (kept 7 days) using the same two functions; it runs
automatically when `steps` is empty and spans exist, like the existing rollup backfill.

Rejected alternative: computing the map from raw `spans` with a self-join on every page view. Simple, but the only index is
`(service, start_ts)`; at 1 million spans a 7-day map would be a multi-second query.

### 3.3 API amendment U-1: `docs/UI_API.md` (additive section, same style as the Guard sections)
`GET /api/v1/apps/{app}/map?env=&range=&limit=` - `limit` = most important steps to return (default 60, max 150).
`Cache-Control: max-age=15`. Not a list endpoint: no `items` / `next_cursor` (like `summary`).
```json
{
  "app": "job-hunter", "env": "prod", "range": "24h", "generated_at": 1760000600.0,
  "state": "ok",
  "requests": 1240,
  "highlights": {"slowest": "st_3fa9c1d2e0b7", "costliest": "st_3fa9c1d2e0b7", "failing": null},
  "steps": [{
    "id": "st_3fa9c1d2e0b7", "kind": "llm", "title": "score_resume", "kind_label": "Asked the AI model",
    "detail": "llama-3.3-70b", "entry": false,
    "code": {"function": "app.pipeline.score_resume", "file": "app/pipeline.py", "line": 74, "seen_at": 1760000500.0},
    "calls": 1180, "previous_calls": 1102,
    "failed": 3, "failed_ratio": 0.0025, "previous_failed_ratio": 0.0,
    "typical_ms": 2100, "previous_typical_ms": 1900, "approx": true,
    "time_share": 0.81,
    "cost_usd": 1.42, "previous_cost_usd": 1.10, "cost_below_usd": 0.0,
    "last_failure": {"ts": 1759999000.0, "trace_id": "4bf9...", "error_type": "rate_limit"},
    "first_seen": 1759000000.0, "last_seen": 1760000590.0
  }],
  "edges": [{"from": "st_91ab...", "to": "st_3fa9c1d2e0b7", "calls": 1180, "failed": 3}],
  "hidden": {"steps": 0, "edges": 0},
  "explain_available": false
}
```
- `state`: `ok` | `learning` | `empty` (3.5). `title` and `kind_label` are final user-facing text; the kind sentences are the existing
  `STEP_NAMES` (api_ui/requests.py:32), moved to a shared module so the Request story and the map cannot disagree.
- `time_share` = this step's own time / all own time in the range (0..1). `code` is `null` for old SDKs and for `db` / `http_client` steps.
- `last_failure.trace_id` is `null` once the request is older than span retention (7 days), so the UI never links to a dead page.
- `hidden` counts what `limit` cut off. Steps are ranked by own time, then cost, then failures; a failing step is never cut.
- Every number has its `previous_*` twin (same-length period before), so the UI computes no business logic (as in `summary`).
- Second additive change (A6 only): `StoryStep` in `GET /requests/{trace_id}` gains optional `step_id`, so a request story step can link to the map.
- Contract tests as required by UI_API: Pydantic model in new `api_ui/models_map.py`, a `maps` key in every golden file in
  `docs/ui-api-examples/` (existing keys: apps, setup, summaries, insights, requests, stories, advanced, quality, ai), OpenAPI re-exported.

### 3.4 Query cost on a large database
- Reads touch only `steps`, `step_rollups`, `step_edges`, by primary-key prefix `(service, env, bucket_ts range)`. Never raw `spans`.
- Worst case for the 7-day range with the comparison period: 150 steps x 2,016 buckets = about 300,000 rollup rows, and edges
  bounded the same way. Typical apps (20 steps, sparse buckets) read a few thousand rows.
- Target: p95 under 200 ms with 1 million spans and 100 steps stored, measured and printed by the stack check the way
  `scripts/ci_ui0.py:122` does for `summary` (hard gate 500 ms, same as there). If the worst case misses the target, the fix is
  hourly buckets for ranges of 24 h and more, not a cache layer.
- Write cost: two extra indexed selects and three upserts per ingest batch. A2 and A3 must print ingest throughput before and after.

### 3.5 Brand-new install, little data
| Situation | `state` | What the screen says |
|---|---|---|
| no events ever | `empty` | same redirect to Setup as Overview |
| events, but fewer than 20 requests in the range, or first event under 10 minutes ago | `learning` | the map so far, plus "Still learning" and no slowest / costliest claims |
| only endpoints, no steps inside them | `ok` | the endpoints, plus a hint with the `lo.span` snippet to see inside a request |
| app uses an old SDK (no `code.*`) | `ok` | steps without file and function, plus one line: update the toolkit to see where each step lives |
| no "before" period yet | `ok` | `previous_*` are `null`; the UI says "Needs more traffic to compare with usual" (existing string) |

## 4. UI

Screen **App map**, route `/apps/:app/map`, shortcut `g m`, nav item after Requests (inside "More" on phones; check
`components/AppShell/AppShell.tsx`). Lazy-loaded like every screen but Overview. No new design system: existing tokens, `ScreenTitle`,
`Tabs`, `BarList`, `Disclosure`, `States`, `StatusBadge`, `RangeSwitcher`. **No new npm dependency** (no graph library).

Question (P2): **"How does my app work, and where do time and money go?"**
Answer first (P1): one sentence, e.g. "job-hunter has 14 steps. Most of the time goes to score_resume, which asks the AI model."

### 4.1 Layout
```
  How does my app work, and where do time and money go?
  job-hunter has 14 steps. Most of the time goes to score_resume, which asks the AI model.
  Show: [Time] [Cost] [Failures]                                  View: [Picture] [List]

  POST /apply ----> retrieve ---------> SELECT
       |       \--> score_resume        (AI model, 81% of the time, $1.42)
       \----------> send_email          (background job)
  GET /jobs ------> SELECT

  [selected step]  score_resume - Asked the AI model (llama-3.3-70b)
                   In your code: app/pipeline.py, line 74, function score_resume
                   Runs 1,180 times a day. Typically about 2.1 s (usual: 1.9 s). Cost $1.42 (usual: $1.10).
                   Started by: POST /apply.  Last failure: 2 hours ago, rate_limit - Open that request
```
Options considered for the graph:
| Option | For | Against | Decision |
|---|---|---|---|
| **A. List**: each starting point with its steps nested under it, a bar per row (`BarList` look). A shared step repeats with "also used by 2 others". | works at 320 px, plain HTML, screen readers get it for free, scales to hundreds of rows | less "map-like" | **build first (A4); always available; the default under 768 px and for big apps** |
| **B. Picture**: columns left to right (starting points, then what they start), boxes are real buttons, lines drawn in one SVG behind them. Layout is a small pure function (longest-path layering, order by parent position). | shows the shape of the app at a glance | unreadable past about 40 boxes | **build second (A5); the default from 768 px when 40 steps or fewer** |
| C. Free-form or force-directed graph | looks impressive | unstable between visits, bad on phones, needs a library, hard to make accessible | rejected |

"Show" changes what the bar length and the emphasis mean (time share, cost, failed share); it is URL state (`show=`, `view=`, `step=`).
Calm by default (P4): amber or red only on a step that is failing now; cost and slowness use bar length and text, not alarm colours.

### 4.2 States
- **Loading:** skeleton with the same row heights as the list (no layout shift, UI_ARCHITECTURE Section 7).
- **Empty / learning / endpoints only / old SDK:** per 3.5. Never an empty canvas (P8).
- **Error:** the existing `States` component and strings (`states.unreachable`, `states.failed`, `states.retry`).
- **Too big:** more than 40 steps -> the picture shows the 25 most important for the current "Show" choice, with one line saying how
  many are hidden and a button to open the full list. `hidden.steps > 0` from the API adds "and N rarely used steps".
- **Step not found** (`step=` from an old link): the map without a selection, plus "That step has not run in {range}."

### 4.3 Keyboard and screen readers (axe runs on this screen in every scenario and theme, like the others)
- List view: nested `<ul>`; each row is one `<button>` with a full sentence as its name
  ("score_resume. Asked the AI model. Started by POST /apply. Typically about 2.1 seconds. Cost $1.42.").
- Picture view: the SVG with the lines is `aria-hidden`; the boxes are `<button>`s in DOM order (column, then position), so Tab alone
  reaches everything. Arrow keys are an extra: Right = first step it starts, Left = what started it, Up / Down = within the column.
  Enter opens the step panel, Escape closes it and returns focus to the box. Arrows between steps are also listed as text in the panel
  ("Started by", "Starts"), so nothing is conveyed by lines alone.
- "See the numbers": a plain table of all steps behind a `Disclosure` (the same pattern as `ai.chart.numbers`).
- Failing is shown by the word "Failed" and an icon, never by colour alone. Focus ring from the existing tokens.
- At 200% zoom or under 768 CSS px the screen switches to the list. Reduced motion: no animated lines, no animated layout.

### 4.4 Copy strings (to add under `map` in `ui/src/copy/en.ts`; checked against the banned list in `ui/scripts/check-copy.mjs`)
```ts
nav: { map: "App map" },
questions: { map: "How does my app work, and where do time and money go?" },
map: {
  answer: {
    steps: (app: string, n: number) => `${app} has ${count(n)} ${plural(n, "step", "steps")}.`,
    time: (title: string, kind: string) => `Most of the time goes to ${title} (${kind}).`,
    cost: (title: string, cost: string, range: string) => `${title} cost the most: ${cost} in ${range}.`,
    noCost: (range: string) => `Nothing cost money in ${range}.`,
    failing: (title: string, n: number) => `${title} failed ${count(n)} ${plural(n, "time", "times")}.`,
    noFailures: (range: string) => `No step failed in ${range}.`,
  },
  show: "Show", lens: { time: "Time", cost: "Cost", failures: "Failures" },
  view: "View", views: { picture: "Picture", list: "List" },
  starts: "Where work starts",
  alsoUsedBy: (n: number) => `also used by ${count(n)} ${plural(n, "other", "others")}`,
  kind: { http_server: "A page or action your app serves", task: "A background job", llm: "A call to an AI model",
          db: "A database lookup", http_client: "A call to another service", redis: "The cache or queue", internal: "A step in your code" },
  panel: {
    inCode: (file: string, line: number, fn: string) => `In your code: ${file}, line ${count(line)}, function ${fn}`,
    noCode: "Update llmops-toolkit in your app to see which file and function this step is in.",
    runs: (n: number, range: string) => `Ran ${count(n)} ${plural(n, "time", "times")} in ${range}.`,
    typical: (v: string) => `Typically takes about ${v}.`, usual: (v: string) => `Usual: ${v}.`,
    share: (pct: string) => `${pct} of your app's time is spent here.`,
    cost: (v: string, range: string) => `Cost ${v} in ${range}.`,
    costBelow: (v: string) => `The steps it starts cost about ${v} more.`,
    startedBy: "Started by", startsNext: "Starts", nothingBelow: "Starts nothing else.",
    lastFailure: (ago: string, type: string | null) => (type ? `Last failure: ${ago} ago (${type}).` : `Last failure: ${ago} ago.`),
    neverFailed: "Has not failed since we started watching.",
    openRequest: "Open that request", failedRequests: "See failed requests", newStep: (date: string) => `New since ${date}.`,
  },
  learning: "Still learning. The map fills in as your app handles more requests.",
  onlyEndpoints: "We can see what your app serves, but not the steps inside. Wrap a part of your code to see it here:",
  tooBig: (shown: number, total: number) => `Showing the ${count(shown)} most important of ${count(total)} steps.`,
  showAll: "Show all steps as a list",
  rarelyUsed: (n: number) => `and ${count(n)} rarely used ${plural(n, "step", "steps")}`,
  stepGone: (range: string) => `That step has not run in ${range}.`,
  numbers: "See the numbers", columns: { step: "Step", runs: "Ran", typical: "Typical time", cost: "Cost", failed: "Failed" },
  explain: { button: "Explain this step", sent: "What is sent", note: "Written by an AI model from the names and numbers above. It has not read your code and can be wrong." },
},
```

## 5. Optional later step: "Explain this step" (A7, OFF by default, needs its own "go")
- Off unless the **server** has `LLMOPS_EXPLAIN=on` plus `LLMOPS_EXPLAIN_BASE_URL`, `LLMOPS_EXPLAIN_MODEL`, `LLMOPS_EXPLAIN_API_KEY`
  (server env only, never in the database or the API, like `LLMOPS_SMTP_*`). When off, `explain_available` is false and the button is not rendered.
- `POST /api/v1/apps/{app}/map/steps/{step_id}/explain` -> `{"text", "model", "generated_at", "cached"}`. Cached per step and input hash
  in a small `step_explanations` table; at most 10 new explanations per minute.
- **Sent to the model, and nothing else:** the step's title, kind, function name, relative file path and line; the titles and kinds of the
  steps that start it and that it starts; its numbers (how often, typical time, cost, failed share); the type of its last error.
- **Never sent:** source code, prompts, responses, log lines, SQL, attribute values, request ids, the API key, the app's URL.
- The panel shows the exact payload under "What is sent" before the first click, and the note in 4.4 with every answer.
- Honest limit: with names and numbers only, the answer is an informed guess. Sending the function's source would make it far better
  and is a separate, opt-in decision that this brief does not propose.

## 6. Sub-steps (each one agent session; each needs "go")

Order: A0 -> A1 -> A2 -> A3 -> A4 -> A5 -> A6, then optional A7. `requires`: backend phases 3, 5, 6, 7 and U0, U4, U7 (all done).
CI file for the stack: new `scripts/ci_map.py`, registered in `scripts/ci_stack_check.py`, run in both `--mode core` and `--mode advanced`.

### A0 - Contracts and fixtures (no behaviour change)
**Build:** E-1 in `docs/EVENT_CONTRACT.md` (header becomes v1.2); U-1 section in `docs/UI_API.md`; Section 5.9 and glossary rows in
`docs/PRODUCT_UX.md`; track A row in `docs/UI_PHASES.md`; `llmops_server/api_ui/models_map.py`; a `maps` entry in all eight
`docs/ui-api-examples/*.json`; endpoint in a new `api_ui/map.py` with its own router (`router.py` is at 287 lines) returning
`state: "empty"`; `python scripts/export_ui_openapi.py`, `npm run gen:api`; `DECISIONS.md`.
**Acceptance (CI):** contract test validates every golden `maps` entry against the model (`tests/test_ui_map_contract.py`);
`ui` job step "API types are up to date" passes; schema test proves a span with the four new attrs is accepted and one without them
still is; every existing job green and unchanged.

### A1 - SDK records where a step lives
**Build:** new `llmops_toolkit/codeloc.py` (relative path, outside-root rule, never raises); `spans.py`, `instrumentation/fastapi.py`,
`celery.py`, `llm.py`; `config.py` (`LLMOPS_CODE_LOCATION`); reserved keys placed first for `sanitize_attrs`; version bump;
`examples/demo_app/pipeline.py` gets one `step.label`; `docs/quickstart.md`.
**Acceptance (CI):** unit (`tests/test_codeloc.py`): the three `code.*` attrs are present and correct for an endpoint, a task, a tracked
AI call and `lo.span`; no value is ever an absolute path (project root in a temp folder, on Linux and with a Windows-style path);
a file outside the root sends none; `off` sends none; a broken frame lookup (monkeypatched to raise) still emits the span; 32-key limit
keeps the reserved keys; printed overhead per `lo.span` under 5 microseconds on the CI runner (report, gate at 20). Stack (`ci_map.py`):
demo traffic, then spans in Postgres carry `code.file` starting with `examples/demo_app/`.

### A2 - Steps and step rollups at ingest
**Build:** migration `0008_app_map.py`; `models_map.py` (server tables, in `llmops_server/models_map.py`; the API models are `api_ui/models_map.py`); new package `llmops_server/appmap/` (`steps.py`: `step_key`, titles;
`rollup.py`: accumulation and upsert, kept out of `rollups.py`); hook in `db.py`; map pass in `backfill.py`; `retention.py`; `config.py`.
**Acceptance (CI):** unit (`tests/test_appmap_steps.py`): `step_key` for every kind, old-SDK fallbacks, the publish/task rule, eval spans
left out, the 151st step becomes `other`; a span retried in the same batch and in a later batch is counted once; `llm` cost lands on the
right step. Stack: for each step, `calls` equals `COUNT(*)` of matching raw spans and cost equals `SUM(cost_usd)` within 0.1%; after
truncating the map tables, backfill restores the same totals; ingest throughput before / after printed.

### A3 - Edges and the real `/map` endpoint
**Build:** `appmap/edges.py` (the two lookups in 3.2); `appmap/read.py` (own time, `cost_below_usd`, highlights, states, ranking, `limit`);
`api_ui/map.py`; `api_ui/queries.py` if a range helper is needed; move `STEP_NAMES` to a shared module used by `api_ui/requests.py`.
**Acceptance (CI):** unit (`tests/test_appmap_edges.py`, `tests/test_ui_map.py`): child first, parent first, same batch, retries -> each
arrow counted exactly once; no arrow from a step to itself; missing parent adds nothing; `learning` under 20 requests; a failing step
survives `limit`. Stack (`ci_map.py`): the demo app's map contains `GET /items/{item_id}` -> `load_item`, an endpoint -> `retrieve`
**(guess: confirm which demo route calls `pipeline.answer`)**, an AI step with cost above 0 and the enqueue endpoint -> its task; numbers
equal database sums within 1%; p95 of `/map` printed on a seeded database (1 million spans, 100 steps), target 200 ms, gate 500 ms.

### A4 - Screen, list view, states, copy
**Build:** `ui/src/screens/AppMap.tsx` + `.module.css` + `.test.tsx`; `routes.tsx` (lazy); `lib/shortcuts.ts` (`m`); `components/AppShell`
(nav item); `copy/en.ts`; `api/` hook; `mocks/scenarios/map.ts` + `index.ts` (all scenarios, plus mock-only variants `big` with 80 steps,
`learning`, `endpoints-only`, `old-sdk` **(guess: check how `mockClient.ts` and `ScenarioMenu` can carry a variant)**); `e2e/map.spec.ts`;
`SCREENS` in `e2e/everywhere.spec.ts`; `e2e/shots.spec.ts`; shortcut list on Advanced.
**Acceptance (CI):** Vitest for the answer sentences and each state; per-scenario e2e asserts the answer sentence, the step count and the
failing step in `degraded`; axe on the screen x scenario x theme x 390 / 768 / 1280; 200% zoom; keyboard-only path from the nav to a
step panel and back; `lint:copy` passes; `npm run size` budget unchanged for initial JS; screenshots in the `ui-screenshots` artifact.

### A5 - Picture view
**Build:** `ui/src/components/StepMap/` (`layout.ts` pure function, `StepMap.tsx`, CSS module); "Show" and "View" controls; too-big state.
**Acceptance (CI):** Vitest for `layout.ts`: every step placed once, no two boxes overlap, loops in the data do not hang it, same input
gives the same output, 80 steps handled; e2e: arrow keys follow the arrows, Escape returns focus, `big` shows 25 boxes plus the
message and "Show all steps as a list" works, under 768 px the list is shown; reduced-motion run has no animation; axe clean;
no console errors; `package.json` has no new dependency; screenshots for `healthy`, `degraded`, `big` in 2 themes x 3 widths.

### A6 - Connections, live proof, docs
**Build:** optional `step_id` on `StoryStep` (`api_ui/models_requests.py`, `requests.py`, goldens, types) and a "See this step on the app map"
link in `RequestStory.tsx`; "Open that request" / "See failed requests" links from the panel (Requests already takes `tab=failed&route=`);
`ui/e2e-live/map.spec.ts`; README screenshot; `docs/quickstart.md` section "See how your app works"; review file `docs/ui-review/A.md`
with the 5-second test, via the `llmops-ui-review` skill.
**Acceptance (CI):** live e2e (`ui-live` job): post a seeded request with a parent, a child and an AI call to the real server, open the
map, see three steps, one arrow chain and the seeded cost; follow the link from the request story to the selected step and back by
keyboard; mock e2e for both link directions; Pages demo shows the map in every scenario.

### A7 - Explain this step (optional, off by default)
**Build:** Section 5: `llmops_server/appmap/explain.py`, endpoint, `step_explanations` in migration 0009, panel button and "What is sent".
**Acceptance (CI):** unit: the payload contains only the allowed fields (a test fails if any attr value, log line or content field
appears); with `LLMOPS_EXPLAIN` unset the endpoint returns 404 and no button renders; stack: with `examples/fake_llm` as the model, the
answer appears and a second click is served from the cache; rate limit returns 429; axe clean.

## 7. Risks and open questions for the owner

Risks
1. **Readability at 50+ steps.** The picture stops being useful around 40 boxes. Mitigation is in the design: list view as the base,
   picture limited to the 25 most important, the 150-step cap, `other` buckets. Residual risk: an app whose step names contain ids
   (`lo.span(f"user {id}")`) fills the cap with noise. Proposed: the server collapses names that differ only by digits; A2 must test it.
2. **Wrong or stale names after a rename.** Identity is the name. Renaming a route, task, span or (for AI steps) function creates a new
   step; the old one fades out when it leaves the time range, and the new one says "New since". History is not joined. File and line
   are "as last seen": they are wrong between an edit and the next time the step runs, and line numbers drift with every edit above
   the function. A humanised or AI-written name can also simply be wrong; the panel always shows the real function name next to it.
3. **Relation to the old trace page.** Old trace page (`/ui/traces/{id}`, Phase 7) = one request, raw. Request story = one request, plain
   words. App map = all requests added together. The map links only to the request story and adds no dependency on the old page, so
   retiring it stays an independent decision (note: `api_ui/requests.py` imports `waterfall` from `ui_view.py`, which must survive).
4. **Ingest cost.** Edge lookups add database reads to the write path, which today only writes. If A3's printed throughput drops by
   more than 15%, fall back to a background job that builds edges a few minutes late.
5. **Missing pieces look like truth.** Dropped spans (queue overflow), `db` calls outside a request (`LeafSpan` is inactive without a
   running request) and code that is never wrapped do not appear. The screen must say "based on what ran in {range}", not "your whole app".
6. **Cost passed up to callers is an estimate** when a costly step has several callers. It is marked "about"; the step's own cost is exact.
7. **Apps split across several app names** (API and worker with different `service`): v1 draws one map per app; an arrow that crosses apps
   is dropped and the worker's task looks like a starting point. The demo uses one name for both (tasks.py:21), so CI will not show this.
8. **Frozen contracts.** E-1 and U-1 are additive, but both files are frozen: nothing starts before written owner approval.

Open questions
- **Q1 Docstrings.** The first line of a function's docstring is the best free answer to "what is this for", and AI-written code usually
  has one. Send it (`step.doc`, <=120 chars) by default, only when `LLMOPS_STEP_DOCS=true`, or never? Recommendation: opt-in.
- **Q2 Names edited in the UI.** Let the person rename a step on the screen (a small write endpoint and table, like the Guard ignore list)?
  It helps people who cannot edit the code confidently. Not in A0-A6; say if it should be.
- **Q3 Word for a node.** This brief says "step" (glossary: span -> "step"; the request story says "Step by step"). Alternative: "part".
- **Q4 Order against Phase 15.** A1 changes the SDK. Build track A before the PyPI release, or release first and ship the map in the next version?
- **Q5 Default of `LLMOPS_CODE_LOCATION`.** `relative` (recommended: zero setup, data stays on the person's own server) or `off`?
- **Q6 Nav.** A seventh nav item, or a tab on Requests? Recommendation: its own item; it answers a different question (P2).
- **Q7 Attention findings.** Should a finding link to the step on the map ("ERR-001 comes from this step")? Left out; idea for later.
- **Q8 A7 at all?** Explanations from names and numbers only are modest. Build A7, skip it, or wait for an opt-in "send this function's source"?

---

## Part 2: All code (the code map)

Status: built on branch `feat/app-map` (owner request 2026-12-20; source code rule in section 1, API amendment U-2 approved the
same day). The App map screen gets a switch, **What ran | All code**. "What ran" is Part 1. "All code" lists every route, Celery
task, AI call, database and outside HTTP call the server finds by *reading* the code, then lays on top what ran. Its point: parts
of the code that exist but are **never seen running**.

### Turning it on
Off by default. Set `LLMOPS_CODE_MAP_ROOT` where the server runs (the folder of the app's Python code) and restart. The server
must be able to see that folder: true for `llmops server` on the same machine, or a Docker container with the folder mounted
read-only (`-v /path/to/app:/code:ro` plus `LLMOPS_CODE_MAP_ROOT=/code`). Without a server: `llmops map scan <dir>` prints the same
JSON. Other settings: `LLMOPS_CODE_MAP_INCLUDE_TESTS` (false), `LLMOPS_CODE_MAP_MAX_FILES` (5000), `LLMOPS_CODE_MAP_MAX_FILE_KB`
(1024), `LLMOPS_CODE_MAP_TIME_BUDGET_S` (10).

### Safety (each rule has a test in `tests/test_codemap_safety.py` or `tests/test_codemap_api.py`)
- `ast` only. The scanned code is never imported, executed or compiled; a fixture that writes a file when imported proves it.
- Read-only: `llmops_server/codemap/` has no write, delete, rename, network, subprocess or import machinery (a test reads its
  source); at run time a spy checks that every `open()` is a binary read of a `.py` file and that nothing is changed.
- Only `*.py` files are opened; `.env`, config and data files never are. Ignored folders: hidden ones (`.git`, `.venv`, ...),
  `venv`, `node_modules`, `__pycache__`, `build`, `dist`, `site-packages`, and `tests` / `test` plus `test_*.py`, `*_test.py` and
  `conftest.py` unless tests are included.
- Links: a file link that points outside the folder, and every folder link, are not followed (a warning says so). `dir=` is
  checked after resolving links.
- Every parse problem (syntax error, null bytes, bad encoding, `RecursionError`, `MemoryError`) is a warning on that file.
  Limits: file count, file size, total time; past one, the map is partial and `stats.truncated` is true.
- Output: relative paths only; docstrings cut to their first line and 200 characters, keys and tokens masked with the SDK's own
  redaction patterns (`llmops_toolkit/redact.py`).
- **Auth:** the endpoint is an ordinary `/api/v1` route, so the existing rules apply (sign-in exists since 0.2.0): without a
  password (`llmops password`) the API answers only callers on the same machine (`local_only.py`); with one, every caller must
  sign in (`signin.py`). Both are tested.

### What it finds (`llmops_server/codemap/detect.py`)
| Node type | Found from |
|---|---|
| `route` | `@x.get/post/put/patch/delete/head/options(path)`, `@x.api_route(path, methods=[...])`, `@x.route(...)` where `x` is a `FastAPI()`, `APIRouter()`, `Starlette()` or `Router()` made in the project. Full path = every `include_router(..., prefix=...)` up to the app + `APIRouter(prefix=...)` + the path. Plain strings and module-level string constants are followed; anything else makes `path_complete: false`. |
| `task` | `@shared_task`, `@<Celery()>.task(...)`. Name: `name=` if given, else Celery's default `module.function`. |
| `function` | Project functions reachable (through calls the scan can follow) from a route, a task, or a function that calls an AI model. |
| `llm_call` | A call whose root comes, through the file's imports, from openai, anthropic, litellm, langchain* (model objects only, see Known limits), google.generativeai / google.genai, cohere, mistralai or ollama, and ends in a request method (`create`, `stream`, `invoke`, `generate_content`, `completion`, `chat`, ...). One node per function and provider; `tracked` = the function carries `@lo.track_llm` or is wrapped with `lo.track_llm(...)(fn)`. |
| `datastore` | redis / aioredis, sqlalchemy / sqlmodel, psycopg / psycopg2 / asyncpg, sqlite3 / aiosqlite, `boto3.client("s3")`: any call on the library or on an object it made (one node per kind). |
| `external_http` | httpx, requests, aiohttp: `get/post/.../request/send/stream` on the module or on a client it made (one node per library). |

Edges: `calls` (project function to project function), `enqueues` (`.delay`, `.apply_async`, `send_task("name")` to a task), `uses`.
Node ids are stable: `module.qualname` for functions (the same format as the SDK's `code.function`), `route:<function>:<METHOD> <path>`,
`task:<function>`, `llm_call:<function>:<provider>`, `datastore:<kind>`, `external_http:<library>`.
`summary` = the docstring's first line, else a sentence built from the name and its arrows ("Route POST /search - calls 2
functions, uses openai"). No AI writes anything here.

### How calls are followed (`llmops_server/codemap/resolve.py`)
Names are followed through imports (also names a package re-exports in `__init__.py`), module variables, function locals,
parameters with a type annotation (`client: OpenAI`, `db: Session = Depends(...)`), `with ... as x`, `self.x = ...` in methods,
`self.method()` through project base classes, and LangChain pipes (`prompt | ChatOpenAI()`). **Never guessed:** a call that may go
into the project but cannot be followed is counted in `stats.unresolved_calls` and drawn nowhere: a subscript (`handlers[k]()`),
the result of a call (`getattr(m, n)()`), a parameter without a type (`callback()`), a project module without that name,
`.delay` on something unknown, `send_task` to a name no task has, `self.x()` found in no project class. Method calls on objects of
unknown type (`items.append`, `db.query` without a type) are not counted: they are not project calls. The count covers every
function read, shown or not.

### Schema (`schema_version` 1; JSON Schema in `docs/code-map.schema.json`, written by `scripts/export_ui_openapi.py`)
```json
{"schema_version": 1, "root": "myapp",
 "nodes": [{"id": "route:app.api.search:POST /search", "type": "route", "label": "POST /search",
            "file": "app/api.py", "line": 42, "summary": "Find jobs that match a resume.", "summary_source": "docstring",
            "function": "app.api.search", "method": "POST", "path": "/search", "path_complete": true,
            "task_name": null, "provider": null, "tracked": null, "library": null, "lines": [], "runtime": null}],
 "edges": [{"from": "route:app.api.search:POST /search", "to": "app.pipeline.rank", "type": "calls"}],
 "warnings": [{"file": "app/old.py", "message": "could not be read: syntax error on line 3"}],
 "stats": {"files_scanned": 40, "files_skipped": 1, "unresolved_calls": 2, "edges": 61, "truncated": false,
           "include_tests": false, "nodes_by_type": {"route": 6, "task": 2, "function": 20, "llm_call": 3,
                                                     "datastore": 1, "external_http": 1}}}
```
A contract: changing it needs a `schema_version` bump and tests (`tests/test_codemap_scan.py` checks the committed schema).

### Joining what ran (`llmops_server/codemap/overlay.py`, `llmops_server/appmap/runtime.py`)
No new collector and no new naming: the join uses the step identities of Part 1 (section 2.4), read from `steps` + `step_rollups`.

| Node | Joined to | Key | Numbers |
|---|---|---|---|
| `route` | `http_server` step | `METHOD /route/template` (both sides cleaned with `registry.clean_method` / `clean_route`); if none, the handler's `code.function` with the same method | calls, failed, typical and slowest-1-in-20 time (histogram estimates) |
| `task` | `task` step | the Celery task name; if none, the task's `code.function` | same |
| `llm_call` | `llm` step | `code.function` of the function wrapped by `lo.track_llm` | same, plus cost and tokens |
| `function` | **cannot join** | the running app has no step per function | `not_joinable` / `no_identity` |
| `datastore` (`db`, `redis` steps) | **cannot join** | `db` steps carry the SQL verb (`SELECT`), no code location | `not_joinable` / `no_identity` |
| `external_http` (`http_client` steps) | **cannot join** | `http_client` steps carry the host only, no code location | `not_joinable` / `no_identity` |

- Function names match on whole dotted parts from the end (`app.main.search` = `main.search`): the running app's module names
  depend on the folder it was started from.
- One part to one step, or no match: a part with several candidate steps, or a step claimed by several parts, is `not_joinable` /
  `ambiguous` (never a guess), and the step goes to `unmapped` with reason `ambiguous`.
- **"Never seen running" is said only where the running app could have shown it:** a route or task whose kind sent data in the
  range (else `no_data` / `kind_missing`: FastAPI or Celery may not be instrumented), or an AI call inside `lo.track_llm` (the
  decorator proves it would have been recorded). An AI call outside `lo.track_llm` is `not_tracked` / `not_wrapped`, never
  "never seen running". Nothing at all from the app in the range: every node is `no_data` / `no_app_data`.
- Steps of kind `http_server`, `task` or `llm` that match no part are listed in `unmapped`, never dropped.
- The time range is the screen's existing range switch.

### Known limits (best effort, static)
- Only what is written plainly is found. Not followed: routes added with `app.add_api_route(...)` or Starlette `Route(...)` lists,
  sub-apps from `app.mount(...)`, routers built in loops or returned by factories, dependency-injected callables, Celery tasks made
  by calling `app.task(fn)` instead of decorating, class-based views, monkey-patching, `importlib`.
- LangChain: only model objects count as AI calls (`Chat*`, `*LLM`, `*Embeddings`, `init_chat_model`, anything from a
  `chat_models` / `llms` / `embeddings` module); a prompt template's or parser's `.invoke` does not. In a pipe the model side
  is used. A chain built from variables (`prompt | llm`) is not followed.
- Datastore matching is by import: `sqlalchemy.select(...)` counts as using the SQL database, which it builds a query for.
- The running app cannot tell which line made a database or HTTP call, so those are not joined (table above).
- A route served under a prefix the scan could not follow is still joined through its handler function when that is unique.
- Files and lines are as read now, the numbers come from the selected range: a part renamed today shows "never seen running"
  until it runs under its new name.
- Big projects: past 5000 files, 1 MB per file, 10 s or 2000 parts the map is partial and says so.
