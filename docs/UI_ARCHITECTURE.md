# UI architecture

How the product UI is built, served and tested. Product intent is in `docs/PRODUCT_UX.md`; visuals in
`docs/DESIGN_SYSTEM.md`; data contract in `docs/UI_API.md`.

## 1. What changes in the overall architecture (additive)

Grafana stops being the product and becomes an optional power-user tool. **Nothing that already works is deleted.**
The backend (SDK, ingest, Postgres, Prometheus, Loki, Grafana, any existing trace page) was built before this UI track,
so the UI is added on top and the stack is simplified last (phase U7).

```
 app + SDK --events--> llmops-server --writes--> PostgreSQL (events, NEW rollups, NEW logs copy, NEW insights)
                          |  serves
                          |-- /            NEW: the product UI (static React build, single-page-app fallback)
                          |-- /api/v1/*    NEW: read API for the UI (reads PostgreSQL only)
                          |-- /v1/ingest   event ingest (unchanged)
                          |-- /metrics     Prometheus format (unchanged)
                          |-- any existing routes (for example a trace page under /ui/...) keep working

 Target state after U7:
   default ("core"):   postgres + llmops-server            <- `llmops up`: 2 containers
   "advanced":         + prometheus + loki + grafana      <- `llmops up --advanced`
 Until U7, all existing services keep starting by default.
```

Consequences
1. **The UI reads PostgreSQL, not Prometheus.** Time series come from small pre-aggregated tables written at ingest.
   Existing data is **backfilled** from the raw tables so the UI is not empty on day one. This keeps PromQL out of the beginner path.
2. **Logs are copied into PostgreSQL** (dual-write; Loki push stays as it is) in a `logs` table with 7-day retention,
   so the request story can show logs without LogQL.
3. **`/metrics`, `docs/METRICS.md`, the Prometheus config and the Grafana dashboards stay as built.** Do not polish them further.
   The UI links to Grafana from the Advanced page.
4. **An existing server-rendered trace page stays until U4** has replaced it with the request story. In U7, ask the owner whether to
   retire it. The SPA fallback must NOT swallow existing routes: exclude `/v1`, `/api`, `/metrics`, `/healthz` and every route that already exists.
5. **Compose profiles (core vs advanced) are introduced in U7**, behind CI that tests both modes. Do not touch a working compose file earlier.

## 2. New storage (additive Alembic migrations; exact DDL is the agent's job, constraints are mine)

Table and column names below are conceptual. Where the repo already has equivalents (spans, llm calls, tasks, eval scores), use the real names
and record the mapping in `docs/ui-review/adoption-audit.md`.

- `minute_rollups(app, env, bucket_ts, requests, failed_5xx, failed_4xx, latency_bucket_counts[], llm_calls, llm_errors,
  input_tokens, output_tokens, cost_usd, llm_latency_bucket_counts[], tasks_ok, tasks_failed)` primary key `(app, env, bucket_ts)`.
- `route_rollups(app, env, bucket_ts, route, method, requests, failed_5xx, latency_bucket_counts[])` with a cap of 200 routes per app (extras collapse to `other`, same rule as `docs/METRICS.md`).
- `model_rollups(app, env, bucket_ts, provider, model, prompt_version, calls, errors, input_tokens, output_tokens, cost_usd, latency_bucket_counts[])`.
- `logs(ts, app, env, level, trace_id, span_id, logger, msg, fields jsonb)` indexed by `(app, env, ts)` and `trace_id`; 7-day retention job.
- `insights(...)` per `docs/INSIGHTS.md`.
- Rollups are upserted at ingest in the same batched write as raw events, and a one-off idempotent **backfill** (`llmops backfill`, also run automatically when rollups are empty and raw data exists) fills history from the raw tables (`INSERT ... ON CONFLICT DO UPDATE`).
  Histogram buckets use the bounds in `docs/METRICS.md`. Percentiles are linear interpolation inside a bucket and are marked approximate.
- Raw `spans` keep 7 days, rollups keep 90 days (configurable). Retention runs daily.
- Target: UI endpoints respond in under 200 ms at 1 million events stored (test with a seeded database in CI, report the numbers).

## 3. Frontend stack (decided; log any deviation)

| Concern | Choice | Notes |
|---|---|---|
| Build | Vite + React 18 + TypeScript (strict) | Node 20 in CI |
| Routing | React Router | URLs listed in Section 5 |
| Data | TanStack Query | polling 5 s on Overview/Attention, 2 s on Setup; app, env and range are URL state |
| Styling | CSS variables from `tokens.css` + CSS Modules | no UI kit, no Tailwind default theme; keep the look ours |
| Charts | custom SVG for Pulse, Sparkline, BarList; Recharts (themed via tokens, wrapped in our `<Chart>`) for time series | wrapper keeps it swappable |
| Icons | `lucide-react` | |
| Fonts | `@fontsource` packages, self-hosted | see `docs/DESIGN_SYSTEM.md` |
| Unit/component tests | Vitest + Testing Library | |
| End-to-end | Playwright (Chromium) + `@axe-core/playwright` | |
| API types | `openapi-typescript` generated from the server's OpenAPI | `npm run gen:api` |
| Copy | `ui/src/copy/en.ts` (all user-facing strings, one place) | `npm run lint:copy` bans jargon outside Details |

## 4. Repo layout

```
ui/
├── package.json  tsconfig.json  vite.config.ts  playwright.config.ts
├── scripts/check-copy.mjs        # banned-terms check (list from PRODUCT_UX Section 8)
├── e2e/                          # *.spec.ts, shots.spec.ts (screenshots)
├── shots/                        # generated PNGs (git-ignored; uploaded as CI artifact)
└── src/
    ├── main.tsx  App.tsx  routes.tsx
    ├── api/            # client.ts, types.ts (generated), mockClient.ts
    ├── mocks/scenarios/  # healthy.ts degraded.ts cost-spike.ts quality-regression.ts silent.ts empty.ts error.ts (seeded, deterministic)
    ├── copy/en.ts
    ├── styles/tokens.css  global.css
    ├── components/     # one folder per component in DESIGN_SYSTEM Section 5
    └── screens/        # Overview, Attention, Requests, RequestStory, AiUsage, Quality, Setup, Advanced
llmops_server/
├── api_ui/             # routers for /api/v1 (thin), response models
├── insights/           # evaluator.py, rules/*.py, templates.py, insights.yaml
└── static/             # built UI copied here by the Dockerfile (git-ignored)
```

## 5. Routes

`/` redirects to the most recently active app (or `/setup` if none). `/apps/:app` Overview,
`/apps/:app/attention`, `/apps/:app/requests`, `/requests/:traceId`, `/apps/:app/ai`, `/apps/:app/quality`,
`/setup`, `/advanced`. Query params: `env`, `range`, plus screen-specific (`tab`, `route`, `a`, `b`).
The server serves `index.html` for any non-API path (single-page-app fallback) and sets caching headers for hashed assets.

## 6. Mock mode (this is how the owner reviews without running anything)

- `VITE_MOCK=1` swaps the API client for `mockClient.ts`, which serves fixtures from `src/mocks/scenarios`.
  A scenario switcher (query `?scenario=degraded`, plus a small dev-only menu) is available in mock builds.
- Scenarios: `healthy`, `degraded` (error spike + slow route), `cost-spike`, `quality-regression`, `silent`, `empty`, `error`.
  All data is seeded and deterministic so screenshots are stable.
- CI builds the mock UI and publishes it to **GitHub Pages**. The owner opens one link and clicks through every screen in every scenario.
  The same link goes in the README as the live demo.
- Fixtures are typed with the generated API types; the same golden JSON files validate the server (see `docs/UI_API.md`).

## 7. Quality budgets (CI-enforced)

- Initial JS <= 200 KB gzipped, total CSS <= 30 KB gzipped (check with `size-limit` or equivalent).
- No console errors or warnings in e2e runs. No layout shift after first paint on fixtures (skeletons match layout).
- axe: zero serious or critical violations on every screen, both themes, widths 390 / 768 / 1280.
- Visual evidence: `npm run shots` writes `ui/shots/<screen>-<scenario>-<theme>-<width>.png`; CI uploads them as the artifact `ui-screenshots`.
- API p95 under 200 ms on the seeded database (reported in the job log).

## 8. Security basics

- UI is read-only except snooze. No secrets in the bundle. The ingest key is never exposed through `/api/v1` except on Setup in local mode.
- CSP header: `default-src 'self'`; no third-party scripts, fonts or analytics. The UI works fully offline on a LAN.
- Phase 14 adds `LLMOPS_UI_AUTH=password` with a signed session cookie and rate-limited login: **Not built** (alpha, owner decision D4, 2026-11-11); the alpha serves the UI to loopback callers only (`LLMOPS_ALLOW_REMOTE_UI`).
