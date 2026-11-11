# FABLE-REVIEW-1: pre-release review (first public alpha on PyPI)

Date: 2026-11-10. Commit reviewed: `d006b27` (working tree clean). Read-only review; nothing was fixed.

How it was done: code reading only. No Docker, no test suites. One wheel was built from a copy of the
sources outside the repo (`pip wheel . --no-deps`) to see what ships. Everything marked "plausible"
or "unverified" was not executed.

Confidence words: **confirmed** = confirmed by reading the code/config (or the built wheel);
**plausible** = follows from the code but needs a test; **unverified** = depends on behaviour of a
third-party tool that was not run here.

## Summary (sorted by severity)

| ID | Severity | Area | Finding | Confidence |
|---|---|---|---|---|
| F-001 | critical | PyPI | README quick start cannot work from PyPI: `llmops up` needs the repo checkout, the wheel has no compose file and no built UI | confirmed |
| F-002 | high | Writer / beacon | One bad row sinks the whole 500-row batch; the public beacon key can send such a row on purpose | plausible |
| F-003 | high | Beacon | Rate limiter is per (IP prefix + User-Agent): rotate the User-Agent and it is bypassed; storage grows without bound and real ingest gets 429 | confirmed |
| F-004 | high | Beacon privacy | "The IP is hashed at once and never stored" is not true for the shipped stack: Caddy and uvicorn access logs write raw IPs | confirmed (config) / unverified (log content) |
| F-005 | high | Beacon in prod | The prod stack cannot run the beacon: `/guard.js` is not routed, Guard env vars are not passed, and behind Caddy every visitor has the proxy's IP | confirmed / unverified (uvicorn default) |
| F-006 | high | Server auth | `/api/v1` and the UI have no auth and `/api/v1/setup/status` returns the full ingest key; `LLMOPS_UI_AUTH` is documented but does not exist | confirmed |
| F-007 | high | Writer | A Postgres restart longer than about 1.5 s loses every batch taken from the queue, after the client already got 202 | confirmed |
| F-008 | high | PyPI | The wheel installs a top-level package called `cli` | confirmed (wheel) |
| F-009 | high | PyPI | No license: no `license` field, no LICENSE file | confirmed (wheel) |
| F-010 | medium | Beacon key | The public beacon key is an HMAC of the API key: a weak API key can be guessed offline; the two keys cannot be rotated separately | confirmed |
| F-011 | medium | Rollups | SDK retries double count LLM calls, cost, tasks, logs and interactions (no unique key) | confirmed |
| F-012 | medium | Rollups | `llmops backfill` deletes rollup history older than the raw data (7 days for requests), yet says "safe to run again" | confirmed |
| F-013 | medium | SDK | One invalid setting (for example `service="MyApp"`) throws away all settings including URL and API key | confirmed |
| F-014 | medium | SDK client id | Without `LLMOPS_GUARD_SALT` ids differ per worker process and change on restart; behind a load balancer all visitors share one IP | confirmed |
| F-015 | medium | SDK capture | App logs are captured by default with no redaction hook; URL paths and (with capture on) a positional string argument can carry secrets | confirmed |
| F-016 | medium | Beacon | Fake interaction events: any `service`, `env` and free-text `page`; the text reaches finding titles, emails and webhooks | confirmed |
| F-017 | medium | Server | The server assumes one process: several workers or replicas race the migrations and send every alert several times | confirmed |
| F-018 | low | Server | A slow or failing Loki makes all ingest answer 429 | plausible |
| F-019 | low | Retention | One big DELETE per table; a failed run waits a full day; future-dated rows and `notifications` are never purged | confirmed |
| F-020 | low | Writer | Queues are bounded by row count, not bytes (worst case gigabytes); dropped batches have no metric | confirmed |
| F-021 | low | SDK | `init()` called twice and process exit can block up to 5 s (7 s with online eval); forked children that exit with `os._exit` lose their buffer | confirmed |
| F-022 | low | SDK | `asyncio.iscoroutinefunction` is deprecated in Python 3.14: `@track_llm` warns, and raises under `-W error` | unverified |
| F-023 | low | SDK | Any client can set the trace id through `x-llmops-trace` | confirmed |
| F-024 | low | Server | Webhook address check can be bypassed by DNS that changes between check and send | plausible |
| F-025 | low | Server | CSP only on the UI's index page; no Host or Origin check (DNS rebinding reaches the unauthenticated API) | confirmed / plausible |
| F-026 | low | Rollups | An eval score whose run row landed in the previous batch is not counted in `events` | confirmed |
| F-027 | low | guard.js | Page paths can carry personal identifiers; `sessionStorage` is used without a consent note | confirmed |
| F-028 | low | PyPI | Packaging polish: `.dev0` version, no classifiers/URLs/authors, relative images in README, `llmops` without typer prints a traceback, `llmops demo` needs the checkout | confirmed |
| F-029 | low | Repo | Internal process files are public; no secrets or personal paths found | confirmed |

Areas that look fine (one line each):
- API key check: timing-safe (`hmac.compare_digest`), empty or missing key is always 401, auth happens before the body is read.
- Request limits: 1 MB raw and after gzip (bounded decompress), 500 events, 16 KB / 10 events for the beacon, deep JSON handled.
- SQL: no SQL built from request data (one `LOCK TABLE` over constant names in `backfill.py:76`).
- XSS: React escapes everything, no `dangerouslySetInnerHTML`; the three `href={...}` sites take constants or server config; Jinja autoescape is on for the trace page.
- CORS: no CORS middleware, so the API is closed to other origins; the beacon uses `no-cors` `text/plain` and needs none.
- IP in data: no raw IP in DB rows, metrics labels or exception messages of the server code itself (logs are F-004).
- Default salt: random per process, not a fixed public constant (the cost of that is F-014).
- LLM content: prompts, responses and SQL text are off by default (`LLMOPS_CAPTURE_CONTENT=false`); error messages are never sent, only the class name.
- Beacon key scope: accepted only on `/v1/ingest?key=`, only for `interaction`, and the server overwrites `client`.
- Migrations 0004 and 0005: additive `CREATE TABLE` only, match the models, transactional on PostgreSQL.
- SDK hot path: `emit`, `span`, the FastAPI middleware, Celery signals and the log handler are guarded; the buffer is bounded and drops the oldest; fork is handled (`os.register_at_fork`, pid check in online eval).

---

## Findings

### F-001 (critical) README quick start cannot work from PyPI
- **Where:** `README.md:19-22`, `cli/stack.py:48-59`, `docker/docker-compose.yml:38-40`, `pyproject.toml:39-44`, `llmops_server/api_ui/spa.py:34`, `.gitignore` (`llmops_server/static/`).
- **What:** `llmops up` looks for `docker/docker-compose.yml` in the current folder and that compose file builds the server image from the repo (`context: ..`, needs `ui/`). The wheel contains neither the compose file nor a built UI (`llmops_server/static/` does not exist and is not package data).
- **Scenario:** fresh venv, `pip install "llmops-toolkit[cli,server]"`, `llmops up` -> "compose file not found ... Run from the llmops-toolkit checkout". Running `uvicorn llmops_server.main:app` by hand gives an API with a 404 at `/`.
- **Fix:** decide the PyPI story before release. Either publish a server image (with the UI) and ship a compose file inside the package that pulls it, or build the UI into `llmops_server/static/` in the release job and add it to package data, plus a `llmops server` command. Add a CI job that installs the built wheel in a clean venv outside the repo and runs the README commands.
- **Confidence:** confirmed (wheel built and listed: 122 files, no `static/`, no compose). `llmops up` itself was not run.

### F-002 (high) One bad row sinks the whole batch; the public beacon key can cause it
- **Where:** `llmops_server/worker.py:72-86`, `llmops_server/db.py:84-119`, `llmops_server/schemas.py:39` (`env`), `:146` (`page`), `:75-76` and `:108` (ints without upper bound), `llmops_server/rollups.py:108`.
- **What:** a batch of up to 500 mixed rows is one transaction. If any row fails, the batch is retried 3 times and then all of it is dropped. Validation lets through values PostgreSQL rejects: a NUL character (`\u0000`) in any string (`page`, `env`, log `msg`, span `name`, attrs), integers above 2^31 (`input_tokens`, `output_tokens`, `retries`), and a negative `http.status` together with `client.id` (gives `-1xx`, 4 characters for a `varchar(3)`).
- **Scenario:** (a) attacker with the public beacon key posts one interaction per second with `"page": "\u0000"`; each lands in a batch with real spans and LLM calls and the whole batch is lost. (b) No attacker: an app logs a line containing a NUL byte and 499 unrelated rows vanish with it. SQLite accepts NUL, so unit tests do not see this.
- **Fix:** reject or strip NUL in every string at validation; put upper bounds on integer fields; clamp the status class. Independently, when a batch fails with a data error, fall back to inserting rows one by one (savepoints) so only the bad row is dropped, and count it in a metric.
- **Confidence:** plausible, needs a test on PostgreSQL (psycopg refusing NUL in text and JSONB was not run here).

### F-003 (high) Beacon rate limiter is bypassable; storage and the shared queue are exposed
- **Where:** `llmops_server/beacon.py:38-65`, `llmops_server/ingest.py:83-88`, `llmops_toolkit/instrumentation/client_id.py:62-73`, `llmops_server/schemas.py:144`, `llmops_server/retention.py:61-63`.
- **What:** the limiter key is the visitor id = hash(IP /24 prefix + User-Agent). The User-Agent is chosen by the sender, so each new User-Agent string is a new visitor with a fresh 60 events/minute. There is no global cap per key, per service or per day, and no Origin allow-list. `X-Forwarded-For` is not the weak point (the server does not read it); the User-Agent is. A third party can also paste the public key into a busy site and let real browsers do the flooding.
- **Consequences:** `interactions` grows without bound for 8 days (about 150 bytes a row; 100 requests/s of 10 events is roughly 86 million rows a day). Rows with `ts` in the future are never purged (`ts < cut`). Beacon rows share the DB writer queue, so a flood pushes it to 90% and authenticated SDK ingest gets 429. The Guard rules read only the newest 20,000 rows (`guard/data.py:116`), so a flood also hides real visitors. Above 5,000 distinct clients in a minute the limiter rebuilds its dict on every call (`beacon.py:57-58`), which costs CPU on the event loop.
- **Fix:** add a global budget per beacon key and per service (events per minute and rows per day) that drops beacon data before it reaches the shared queue; key the limiter on the IP prefix alone; clamp `ts` to "now +/- a few minutes" for beacon events; optional allowed-origins setting checked against `Origin`; prune the limiter on a timer, not per call.
- **Confidence:** confirmed by reading.

### F-004 (high) Raw visitor IPs are written to logs in the shipped stack
- **Where:** `docker/caddy/Caddyfile:23` (`log`), `docker/server/Dockerfile:19` (uvicorn access log on by default), claim in `docs/GUARD.md:145` and `docs/quickstart.md:352`.
- **What:** the application code hashes the IP and stores only the hash, but the stack around it logs the request. Caddy's access log records the remote IP, URI (with the beacon key) and headers including User-Agent for every beacon request; uvicorn's access log prints the peer address. Docker keeps both with no size limit by default.
- **Scenario:** a site owner adds guard.js on the strength of "never stores the IP"; `docker logs llmops-prod-caddy-1` shows every visitor's IP and User-Agent.
- **Fix:** turn off or filter access logging for `/v1/ingest` in Caddy (or drop `remote_ip` and headers from the log format), start uvicorn with the access log off, set a Docker log size limit, and reword the docs to say what is and is not logged.
- **Confidence:** confirmed that both logs are enabled; unverified what exactly each line contains (stack not started).

### F-005 (high) The beacon cannot work with the production stack
- **Where:** `docker/caddy/Caddyfile:10`, `docker/docker-compose.prod.yml:67-79`, `docker/server/Dockerfile:19`, `docs/quickstart.md:370-372`, `llmops_server/beacon.py:38-46`.
- **What:** three gaps. (1) Caddy only routes `/v1/ingest`, `/v1/services`, `/healthz`; `/guard.js` returns 404, and guard.js takes its ingest address from its own script URL. (2) The prod compose passes a fixed list of env vars; `LLMOPS_GUARD_SALT`, `LLMOPS_GUARD_BROWSER_RULES` and `LLMOPS_GUARD_CONFIG` never reach the container, so the server salt is random per start and beacon ids can never match SDK ids. (3) uvicorn is started without trusting the proxy, so `request.client.host` is Caddy's address for everyone: all visitors with the same browser version become one visitor id and share one 60/minute budget, so most real reports are refused with 429.
- **Scenario:** owner follows quickstart step "paste this script tag", deploys with `docker-compose.prod.yml`: the script 404s. After adding the route by hand, all Chrome users look like one very fast visitor.
- **Fix:** route `/guard.js` in Caddy, pass the Guard env vars through both compose files, and start uvicorn with proxy headers trusted only for the Caddy network. Add a prod CI check that loads `/guard.js` and posts a beacon through Caddy.
- **Confidence:** confirmed for (1) and (2); (3) rests on uvicorn's default of trusting only 127.0.0.1, unverified here. The local stack has the same IP problem through Docker's port mapping (unverified).

### F-006 (high) No auth on the UI API, and it hands out the ingest key
- **Where:** `llmops_server/api_ui/router.py:104-122` (line 115 `api_key=key or None`), `llmops_server/main.py:101-107`, `llmops_server/api_ui/alerts.py:120-180`, `llmops_server/api_ui/guard.py:65-95`, `docs/UI_API.md:15` and `:124`, `DECISIONS.md:134`.
- **What:** every `/api/v1` route, `/ui/traces`, `/metrics` and `/docs` is open. `GET /api/v1/setup/status` returns the full `LLMOPS_API_KEY`. Open write routes can change alert settings (send findings to any public webhook), ignore visitors and snooze findings. The only protection is the 127.0.0.1 port binding in the compose files. `docs/UI_API.md` describes `LLMOPS_UI_AUTH=password`; no code implements it (grep finds it only in docs). The decision log already says this "must be gated".
- **Scenario:** a PyPI user runs `uvicorn llmops_server.main:app --host 0.0.0.0` or `docker run -p 8765:8765` on a server; anyone who finds the port reads all traces, logs and the ingest key.
- **Fix:** before a public release, at least: stop returning the full key unless the request comes from loopback, refuse to start on a non-loopback bind without an explicit "I know" setting or a UI password, and remove or mark the `LLMOPS_UI_AUTH` text in the docs as not built. See also F-025 for the browser-side route to the same API.
- **Confidence:** confirmed by reading.

### F-007 (high) Database outage loses accepted events
- **Where:** `llmops_server/worker.py:55-86`, `llmops_server/routing.py:148-154`, `llmops_server/ingest.py:83-84`.
- **What:** a failing batch is retried after 0.5 s and 1.0 s, then dropped with a log line. The worker keeps taking new batches and dropping them, so the 50,000-row queue does not act as a buffer during an outage; the 429 back-pressure only starts when the queue is 90% full, which a fast-failing worker prevents. Clients have already received 202. Rows still in the queue at a crash or kill are lost too (in-memory only), and `stop()` waits at most 10 s.
- **Scenario:** Postgres restarts for 20 s (upgrade, out-of-memory). Everything ingested in that window is acknowledged and then discarded.
- **Fix:** treat connection errors differently from data errors: keep the batch, back off and retry until the database is back, and let the bounded queue fill so clients get 429 and the SDK retries. Add a counter for dropped rows and for `submit()` returning False (its result is ignored today).
- **Confidence:** confirmed by reading.

### F-008 (high) The wheel installs a top-level package named `cli`
- **Where:** `pyproject.toml:34` and `:37`.
- **What:** `import cli` now belongs to llmops-toolkit in every environment that installs it. It collides with any project or package that has its own `cli` module, and it cannot be renamed later without breaking the entry point.
- **Scenario:** a user's app has `cli.py` or a `cli/` package; depending on path order either their module or ours is shadowed.
- **Fix:** move it inside a namespaced package (for example `llmops_toolkit.cli` or `llmops_cli`) before the first upload.
- **Confidence:** confirmed (wheel top-level: `cli`, `llmops_server`, `llmops_toolkit`).

### F-009 (high) No license
- **Where:** `pyproject.toml:5-15`; no `LICENSE*` file in the repo.
- **What:** the package metadata has no license and the repo has no license text, so nobody may legally use or redistribute it. Phase 15 lists this as todo.
- **Fix:** choose a license, add the file, the `license` field and the classifier; make sure the sdist includes it.
- **Confidence:** confirmed (METADATA of the built wheel).

### F-010 (medium) A weak API key can be recovered from the public beacon key
- **Where:** `llmops_server/beacon.py:26-30`, `.env.example:6` (`dev-key-change-me`), `llmops_server/api_ui/router.py:120`.
- **What:** beacon key = first 24 hex of HMAC-SHA256(API key, constant), published in every page that loads guard.js. With a human-chosen API key an attacker can test guesses offline and obtain the full ingest key. Also, the beacon key cannot be revoked without changing the API key of every app.
- **Scenario:** owner copies `.env.example`, keeps or lightly edits the key, enables the beacon; the secret key is found with a word list in seconds.
- **Fix:** make the beacon key its own random setting (generated by `llmops up`), or refuse to derive it when the API key is short or a known placeholder. Keys from `llmops up` (`token_urlsafe(18)`) are fine.
- **Confidence:** confirmed by reading.

### F-011 (medium) Retried batches are counted twice
- **Where:** `llmops_server/db.py:27` and `:101-112`, `llmops_server/models.py:47-68`, `llmops_toolkit/transport.py:107-120`.
- **What:** only `spans` and `eval_scores` have a unique key. `llm_calls`, `tasks`, `logs` and `interactions` have none, so `on_conflict_do_nothing` never fires for them. The SDK resends the same batch after a timeout or a 5xx, including when the server did store the first copy.
- **Scenario:** the server is slow for more than 5 s on one request; the SDK retries; that batch's LLM calls, tokens and cost appear twice in the tables, the rollups and the Prometheus counters.
- **Fix:** give `llm_calls` a unique key on (trace_id, span_id) and count only inserted rows as is done for spans; for the other tables add a per-batch id header that the server remembers for a few minutes.
- **Confidence:** confirmed by reading; how often it happens needs a load test.

### F-012 (medium) `llmops backfill` destroys history
- **Where:** `llmops_server/backfill.py:73-78`, `cli/main.py:46-49`, `llmops_server/config.py:21-25`.
- **What:** backfill deletes all four rollup tables and rebuilds them from raw rows. Rollups are kept 90 days, spans and logs only 7 (client rollups 8). After the first week a manual backfill removes request counts, latency and error history older than 7 days. The command help says "safe to run again".
- **Scenario:** a rollup number looks off on day 30, the owner runs `llmops backfill`, and 23 days of request charts are gone.
- **Fix:** rebuild only the time range the raw data still covers and leave older buckets alone; correct the help text.
- **Confidence:** confirmed by reading.

### F-013 (medium) One invalid setting discards all SDK settings
- **Where:** `llmops_toolkit/__init__.py:37-49`, `llmops_toolkit/config.py:14`.
- **What:** if `Settings(...)` fails validation, `init()` falls back to `Settings.model_construct()`: built-in defaults that ignore the environment, so the API key is empty and the URL is the default. The pattern for `service` rejects capitals and spaces.
- **Scenario:** `lo.init(service="MyApp")` -> one warning line, then every batch gets 401 and nothing is monitored.
- **Fix:** normalise the service name (lower-case, replace bad characters) instead of rejecting it, and fall back field by field so valid values survive.
- **Confidence:** confirmed by reading.

### F-014 (medium) Visitor ids without `LLMOPS_GUARD_SALT`, and behind a proxy
- **Where:** `llmops_toolkit/instrumentation/client_id.py:18` and `:62-73`, `llmops_toolkit/instrumentation/fastapi.py:67-68`, `docs/quickstart.md:356-359`.
- **What:** the default salt is random per process. With several web workers that do not share a parent import (uvicorn `--workers`, gunicorn without preload) one visitor gets a different id in each worker, so per-visitor counts are split and rate rules fire late. Ids change on every restart, so the ignore list stops matching. Separately, the id uses `scope["client"]`: behind a load balancer without proxy headers every visitor has the balancer's IP and visitors merge by User-Agent, which makes ordinary traffic look like one very busy visitor. The salt is read from `os.environ` directly, not through `Settings`. With a guessable salt the id is reversible (2^24 prefixes times a known User-Agent).
- **Fix:** warn once at `init()` when Guard ids are on and no salt is set; move the salt into `Settings`; put the proxy note next to the Setup snippet, not only in the quickstart; say in the docs that the id is pseudonymous, not anonymous.
- **Confidence:** confirmed by reading (quickstart already mentions restarts and `--proxy-headers`; multi-worker splitting is not mentioned).

### F-015 (medium) What the SDK captures by default, and no redaction option
- **Where:** `llmops_toolkit/config.py:22`, `llmops_toolkit/instrumentation/logs.py:13` and `:29-55`, `llmops_toolkit/instrumentation/httpx.py:53`, `llmops_toolkit/instrumentation/llm.py:53-57`.
- **What:** prompts and responses are off by default (good), API keys passed as keyword arguments are never read (good). But: (1) every app log record at INFO and above is sent by default, with message, traceback and `extra` fields, and stored 7 days; there is no filter or redaction callback. (2) Outgoing httpx spans store the URL path; some APIs carry a token in the path (Telegram bot URLs). (3) With `LLMOPS_CAPTURE_CONTENT=true`, when there is no `messages`/`prompt` keyword the first positional str/list/dict is taken as the prompt, whatever it is.
- **Scenario:** an app logs `"calling provider with key=%s"` or a user's email at INFO; it is now in the llmops database and in Loki.
- **Fix:** add one optional redaction hook (a function or a list of patterns applied to log messages and attribute values), an ignore list for logger names, and say plainly in the quickstart that logs are captured by default and how to turn it off. Mask path segments that look like tokens.
- **Confidence:** confirmed by reading.

### F-016 (medium) Fake interaction events
- **Where:** `llmops_server/ingest.py:93-98`, `llmops_server/schemas.py:38-39` and `:146`, `llmops_server/insights/rules/guard_browser.py:142-158`, `llmops_server/services.py:35`.
- **What:** with the public key the sender chooses `service` and `env` (any app on the server, there is one key for all) and `page` (any text up to 200 characters). `page` is copied into the title and explanation of GUARD-006/008 findings, which go to the UI, emails and webhooks. Timing numbers are whatever the sender says, so findings can be fabricated at will. Fake service/env pairs can also fill the 1,000-pair tracker behind `llmops doctor`.
- **Scenario:** attacker posts reports with `page` = "https://evil.example/reset - sign in again"; with browser rules on, the owner's daily digest email carries that text and link.
- **Fix:** validate `page` as a path (starts with `/`, safe characters only); accept beacon events only for services that already sent authenticated events; do not let beacon events create tracker entries. Tell owners that beacon data is unauthenticated by nature.
- **Confidence:** confirmed by reading (rules GUARD-006..009 are off by default, which limits this today).

### F-017 (medium) The server assumes exactly one process
- **Where:** `llmops_server/main.py:42-76`, `llmops_server/db.py:37-55`, `llmops_server/beacon.py:49-65`.
- **What:** each process runs migrations at start (no lock), its own retention, insights and notify threads, its own limiter and its own Prometheus counters.
- **Scenario:** someone adds `--workers 4` or runs two replicas: two processes run `CREATE TABLE` at once and one crashes; every alert is sent up to four times; `/metrics` returns a different process on each scrape.
- **Fix:** take a PostgreSQL advisory lock around migrations and around each background job run, and state the single-process rule in the docs.
- **Confidence:** confirmed by reading (the shipped Dockerfile uses one process).

### F-018 (low) Loki problems throttle all ingest
- **Where:** `llmops_server/ingest.py:83`, `llmops_server/loki.py:46-69`.
- **What:** connection failures pause the pusher (good), but HTTP errors from Loki go through three retries per batch. Above a few hundred logs per second the Loki queue reaches 90% and `/v1/ingest` answers 429 for spans and LLM events as well.
- **Fix:** when the Loki queue is full drop logs for Loki only (they are also in PostgreSQL) and never use it for the 429 decision.
- **Confidence:** plausible, needs a test.

### F-019 (low) Retention thread
- **Where:** `llmops_server/retention.py:26-66` and `:99-110`.
- **What:** each table is purged with one unbounded DELETE inside one transaction (long locks and WAL on large tables); a failed run is retried only after the full interval (24 h); rows with future timestamps are never deleted in any table; `notifications` has no retention.
- **Fix:** delete in chunks, retry sooner after a failure, clamp event timestamps at ingest, add `notifications` to the purge.
- **Confidence:** confirmed by reading.

### F-020 (low) Queue memory and missing drop metric
- **Where:** `llmops_server/db.py:62`, `llmops_server/config.py:19-20`, `llmops_server/worker.py:33-38`.
- **What:** 50,000 writer rows and 20,000 Loki items, each allowed up to about 40 KB (8 KB message plus 32 attributes of 1 KB), is gigabytes in the worst case. No metric reports queue depth or dropped rows.
- **Fix:** add queue depth and dropped-row metrics; consider a byte budget.
- **Confidence:** confirmed by reading.

### F-021 (low) Places where the SDK can block or lose data
- **Where:** `llmops_toolkit/_runtime.py:42-51` and `:73-77`, `llmops_toolkit/online.py:123-126`, `llmops_toolkit/instrumentation/celery.py:169-170`.
- **What:** a second `init()` joins the old sender thread for up to 5 s on the caller's thread when the server is unreachable. Process exit waits up to 5 s (plus 2 s with online eval). Forked children that end with `os._exit` (multiprocessing, Celery prefork without `instrument_celery`) lose up to a second of buffered events. `span(name, attrs=<not a dict>)` raises `TypeError` in the caller (`spans.py:15`).
- **Fix:** stop the old runtime without joining on re-init; document the exit wait; guard the `Span` constructor.
- **Confidence:** confirmed by reading.

### F-022 (low) Python 3.14 deprecation in `track_llm`
- **Where:** `llmops_toolkit/instrumentation/llm.py:215`.
- **What:** `asyncio.iscoroutinefunction` is deprecated from 3.14; decorating a function emits a warning, which becomes an exception in projects that run with warnings as errors.
- **Fix:** use `inspect.iscoroutinefunction`; add 3.13 and 3.14 to the CI matrix (CI runs 3.10-3.12).
- **Confidence:** unverified (not run on 3.14).

### F-023 (low) Trace id accepted from any caller
- **Where:** `llmops_toolkit/instrumentation/fastapi.py:22-26` and `:47-49`, `:96-100`.
- **What:** the middleware continues any trace named in `x-llmops-trace`, also from the public internet, and echoes the trace id in every response. A visitor can attach unlimited requests to one trace (a very large request story) or to a trace id they learned.
- **Fix:** accept the header only when a setting lists trusted callers, or make it opt-in; consider not echoing the header by default.
- **Confidence:** confirmed by reading.

### F-024 (low) Webhook address check
- **Where:** `llmops_server/notify/channels.py:24-39` and `:63`.
- **What:** the host is resolved for the check and resolved again by httpx for the request; a DNS name that changes answer in between reaches a private address. Redirects are not followed (good).
- **Fix:** connect to the address that was checked (resolve once and pin it).
- **Confidence:** plausible. Reviewed only in passing (see last section).

### F-025 (low) Browser-side hardening
- **Where:** `llmops_server/api_ui/spa.py:35-38` and `:63-68`, `llmops_server/main.py:87-90`.
- **What:** the CSP is sent only with the SPA fallback page, not with `/index.html` served as a file, `/ui/traces/*` or `/docs`. There is no Host or Origin check, so a web page that re-points its DNS name to 127.0.0.1:8765 can read the unauthenticated API from the owner's browser, including the key in F-006.
- **Fix:** send the security headers from one middleware for all HTML; reject requests whose Host is not an expected name (loopback, `LLMOPS_PUBLIC_URL`).
- **Confidence:** confirmed for the headers; plausible for DNS rebinding.

### F-026 (low) Eval score not counted when its run row is in the previous batch
- **Where:** `llmops_server/db.py:76-82` and `:113-117`, `llmops_server/rollups.py:136-138`.
- **What:** service and env for an eval score come from the run row in the same batch. If the batch boundary falls between the two rows, the score is stored but not added to `minute_rollups.events`.
- **Fix:** carry service and env on the score row from `routing.py`.
- **Confidence:** confirmed by reading; effect is a small undercount.

### F-027 (low) guard.js privacy details
- **Where:** `llmops_server/guard/guard.js:21-25` and `:62-66`.
- **What:** path segments that are not numeric, hex, an email or longer than 24 characters are sent as they are, so `/users/jane-doe` leaves the page. The script writes visit times to `sessionStorage`, which in some jurisdictions needs to be mentioned in the site's consent text. Do Not Track and GPC are honoured.
- **Fix:** let the owner pass a route template or a list of allowed first segments; document the storage use.
- **Confidence:** confirmed by reading.

### F-028 (low) Packaging polish
- **Where:** `pyproject.toml`, `README.md`, `cli/demo.py:7` and `:25`.
- **What:** version `0.1.0.dev0` (pip treats it as a pre-release; an alpha would be `0.1.0a1`); no classifiers, project URLs, authors or `py.typed`; README images and links are relative and will be broken on the PyPI page; the `llmops` command is installed without typer and prints an import traceback unless `[cli]` is chosen; `llmops demo` needs `examples/` from the checkout; `[celery]` pulls SQLAlchemy; only lower bounds on dependencies (acceptable for an alpha, but untested against FastAPI/Starlette/pydantic releases newer than the lock in CI). The `.egg-info` in the tree is stale (git-ignored, harmless).
- **Fix:** fill in the metadata, use absolute image URLs, give a one-line hint when typer is missing, and run `twine check` plus the clean-venv job from F-001.
- **Confidence:** confirmed (wheel METADATA read; `twine check` not run).

### F-029 (low) Repository contents
- **What:** no API keys, private keys or personal file paths were found in tracked files (pattern search over the repo; `.env` is ignored and untracked). `.env.ci` and `.env.prod.ci` hold throwaway values and say so. Tracked internal files a public reader will see: `.claude/`, `AGENTS.md`, `CLAUDE.md`, `START_HERE.md`, `DECISIONS.md`, `PROGRESS.md`, `UI_TRACK_ADOPTION.md`, `guard-track/`. None of them ship in the wheel.
- **Fix:** owner's choice whether to keep them public; nothing blocks release.
- **Confidence:** confirmed for the patterns searched (see last section for limits).

---

## What I did not review

- Nothing was executed against a running stack: no Docker, no PostgreSQL, no browser. Every "plausible" and "unverified" above needs a test, most of all F-002 (NUL and integer overflow on PostgreSQL) and F-005 (client address behind Caddy).
- No test suites were run; test quality and coverage were not reviewed.
- Not read: `ARCHITECTURE.md`, `PRODUCT_UX.md`, `DESIGN_SYSTEM.md`, `UI_ARCHITECTURE.md`, `DECISIONS.md` (grep only), most of `docs/`.
- UI source (`ui/src`): only searched for raw-HTML sinks and `href` sources; components, the mock client, the build output and `package-lock.json` (npm dependency audit) were not reviewed.
- Server code outside the five areas: insights engine and rules other than `guard_browser.py`, `notify/job.py`, `notify/store.py`, `notify/render.py`, `api_ui/summary.py`, `requests.py`, `ai.py`, `quality.py`, `advanced.py`, `ui_view.py`, `trace_data.py`, `metrics_eval.py`, `guard/store.py`, `guard/patterns.py`, migrations 0001-0003 and 0006. `notify/channels.py` and `api_ui/alerts.py` were read once, not in depth.
- SDK code not read: `llmops_toolkit/eval/` (runner, judge, datasets), `pricing.py`. `cli/doctor.py`, `cli/demo.py` and `cli/eval_cmd.py` were only checked for imports.
- PyPI: only the wheel was built (from a copy, outside the repo). The sdist, `twine check`, an actual install in a fresh venv, and the Docker image contents were not checked.
- Secret search covered common key patterns and personal paths in the working tree only; git history was not scanned.
- Grafana dashboards, Prometheus alert rules, Loki config, GitHub workflows and the scripts in `scripts/` were not reviewed.
- Dependency versions were not checked against known vulnerabilities.
