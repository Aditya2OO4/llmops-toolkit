# Security audit, 2026-11-25 (before going public)

Method: bandit (static, Python), pip-audit (installed packages), npm audit (UI), detect-secrets over every tracked file,
a search of the whole git history for key/env files, and a manual read of the parts that face the network: auth, the
local-only and Host/Origin guards, ingest limits, the webhook sender, SQL, the UI's HTML sinks, `guard.js`, docker
compose and Caddy, and the GitHub workflows. Not done: a live penetration test, a fuzz run, a review of the SDK's
behavior inside a host app under attack, Docker image scanning (Docker was not running).

## Verdict
No critical or high issue that lets an outsider read data, run code or get a key. Nothing secret is in the repo or its history.

## Checked and fine
- **Secrets:** no real key, token, password or private key in 109 commits. Hits are placeholders (`change-me`), CI throwaways
  (`.env.ci`, `.env.prod.ci`, labelled "never use anywhere real") and redaction-test fixtures (`AKIAIOSFODNN7EXAMPLE`).
  `.env` is git-ignored; `llmops up` and `llmops server` generate random keys.
- **Production exposure:** Caddy forwards exactly four paths (`/v1/ingest`, `/v1/services`, `/healthz`, `/guard.js`);
  the UI, `/api`, `/metrics`, `/docs` and the page that shows the full API key answer 404 from the internet. Every other
  published port (Postgres, Loki, Prometheus, Grafana, Redis, the server) is bound to 127.0.0.1. Grafana anonymous access is off.
- **Auth:** constant-time key compare (`hmac.compare_digest`); empty key rejects everything; beacon key must differ from the API key.
- **Local-only guard, Host check (DNS rebinding), Origin check on writes, CSP and security headers:** present and tested.
- **Ingest:** 1 MB streaming cap, decompression-bomb cap, 500 events per request, strict field patterns (service names
  `^[a-z0-9._-]{1,64}$`), per-prefix and global budgets on the public beacon.
- **SQL:** SQLAlchemy Core only; no string-built queries.
- **Webhooks (SSRF):** DNS answer checked for global addresses and then pinned for the connection; no redirects followed.
- **Trace page:** Jinja autoescape on, no `|safe`. **UI:** no `dangerouslySetInnerHTML`, `innerHTML` or `eval`.
- **guard.js:** counts key presses, never reads what was typed; no cookies.
- **Dangerous calls:** no pickle, `yaml.load`, `eval`, `exec`, `shell=True`, `verify=False`.
- **Workflows:** no `pull_request_target`, no untrusted event text in `run:` lines, release job only on a `v*` tag.

## Fixed in this change
1. `ci.yml` and `ui.yml` get `permissions: contents: read` (before: the repository default, which can be read/write).
2. The three SHA-1 uses (finding fingerprint, error key, step id) are marked `usedforsecurity=False`. They are ids, not
   security; output is unchanged. This also silences bandit's only "High" findings.
3. A server whose `LLMOPS_API_KEY` is shorter than 16 characters or looks copied from an example file logs a warning
   (`.env.example` ships `dev-key-change-me`). Warning only; nothing is refused.

## Live attack run (same day, own machine)
A real server (SQLite, strong keys) was started on 0.0.0.0 and attacked from loopback and from the machine's LAN
address, so the server saw a non-loopback caller. About 90 scripted checks plus an automated fuzz (schemathesis,
2,675 generated requests over all 26 endpoints).
- **Held:** every screen/API/metrics/docs path answered 403 to the LAN caller, also with spoofed `X-Forwarded-For`,
  `X-Real-IP`, `Forwarded` and a `Host` of 127.0.0.1; the API key appeared in no LAN-visible response. 11 wrong-key shapes
  and the key in the URL were refused. 7 rebinding `Host` values got 421; 4 cross-site `Origin` values and a cross-site
  form POST got 403; no CORS grant. 28 path-traversal variants (encoded, double-encoded, backslash, overlong UTF-8, drive
  letters) leaked nothing. 2 MB body, a 47 KB gzip that inflates to 50 MB, a 4 MB chunked body and 501 events got 413.
  Hostile events (path/newline service names, NaN, negative values) were rejected, not stored. A stored `<script>` payload
  came back escaped on the trace page under a strict CSP. SQL-injection strings in every parameter: no 500s, no delays,
  tables intact. Webhook SSRF: 19 targets (127.0.0.1, `localhost`, `[::1]`, decimal/octal/hex forms, IPv4-mapped IPv6,
  link-local metadata address, LAN address, `file://`, `gopher://`) were all refused and a listener on loopback received
  zero requests. The beacon key can only write click reports and is rate limited (429 after a few requests).
- **Found and fixed:** a NUL byte in a URL path (`/%00../x`) made the static-file lookup raise `ValueError` and answer 500
  (only reachable by a loopback caller; no data leaked). Now caught; test added.
- **Notes, not bugs:** wrong API keys are not rate limited (300 guesses in a few seconds, no lockout; the key is the
  defence, so use a long random one: `llmops up` does); a timestamp in the year 3000 is accepted (retention purges
  future-dated rows); the `Server: uvicorn` header names the server; uvicorn's access log records query strings, so a key
  sent as `?key=` would be logged (the SDK sends it in a header; the beacon key is public by design).
- **Fuzz:** 0 server errors and no tracebacks in the server log. The tool reported "2 errored" cases without detail, which
  I could not explain; they did not show up as server errors.
- **Not done:** Docker image scan (Docker engine not running; `docker/server/Dockerfile` runs as root and several pinned
  images date from 2024, for example Grafana 11.2.0, which should be bumped and scanned); load or denial-of-service
  testing; a live test of Caddy and TLS; the attack run was on Windows only.

## Fixed after the first version of this report
- react-router-dom 6.30.6 -> 7.18.7 (clears both advisories; typecheck, lint, unit tests pass).
- Reverse-proxy warning added to `docs/quickstart.md`.
- A line break in a name inside an alert email subject is flattened instead of failing the email.

## Open, for the owner
- **Commit author email is public** once the repo is public: all 109 commits carry `adityasnalla1412@gmail.com` (F-029).
  Removing it means rewriting history and force-pushing; a "keep my email private" setting only affects new commits.
- **Dev-only npm findings** (2 critical, `vitest` / `tinypool`; 11 moderate): test tooling, never shipped. They matter only
  if someone runs the tests against untrusted code. Upgrade vitest when convenient.
- **certifi < 2026.10.18** and **opentelemetry-api < 1.45.2** (via FastAPI) in the local Python environment: transitive,
  not pinned by this repo. `pip install -U certifi` locally; users get current versions at install time.
- **No login on the UI** (decision D4). Safe by default (loopback only, 403 otherwise). `LLMOPS_ALLOW_REMOTE_UI=true`
  exposes the screens, and the Setup screen still hides the full key from non-loopback callers. A reverse proxy on the
  same machine that does not set `X-Forwarded-For` would make remote visitors look local (now in the quickstart).
- Not covered: a malicious holder of the ingest key can still write false data (by design: the key is the trust boundary).
