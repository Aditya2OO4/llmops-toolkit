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

## Open, for the owner
- **Commit author email is public** once the repo is public: all 109 commits carry `adityasnalla1412@gmail.com` (F-029).
  Removing it means rewriting history and force-pushing; a "keep my email private" setting only affects new commits.
- **react-router-dom 6.30.6** (shipped in the UI): two moderate advisories (open redirect via backslash in `<Link>` /
  `useNavigate`; `deserializeErrors` in SSR hydration). The app is client-only and never navigates to a user-supplied
  address, so it is not reachable as built. The fix is a major upgrade to v7 and needs its own UI test run.
- **Dev-only npm findings** (2 critical, `vitest` / `tinypool`; 11 moderate): test tooling, never shipped. They matter only
  if someone runs the tests against untrusted code. Upgrade vitest when convenient.
- **certifi < 2026.10.18** and **opentelemetry-api < 1.45.2** (via FastAPI) in the local Python environment: transitive,
  not pinned by this repo. `pip install -U certifi` locally; users get current versions at install time.
- **No login on the UI** (decision D4). Safe by default (loopback only, 403 otherwise). `LLMOPS_ALLOW_REMOTE_UI=true`
  exposes the screens, and the Setup screen still hides the full key from non-loopback callers. A reverse proxy on the
  same machine that does not set `X-Forwarded-For` would make remote visitors look local; the docs should say so.
- **A newline in a task or model name** could make an alert email fail (Python rejects the header); the job catches it
  and carries on. Needs the ingest key to trigger. Low.
- Not covered: a malicious holder of the ingest key can still write false data (by design: the key is the trust boundary).
