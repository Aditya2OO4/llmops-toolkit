# Production deployment

One server (a small VM is enough to start: 2 vCPU, 4 GB RAM, Docker + Compose v2) runs the
whole stack from `docker/docker-compose.prod.yml`. It is the same stack as `llmops up`, built on
Prometheus, Loki, PostgreSQL and Grafana, with these differences:

| | dev (`llmops up`) | prod (`docker-compose.prod.yml`) |
|---|---|---|
| public entry | none (everything on 127.0.0.1) | **Caddy** on 80/443, automatic HTTPS |
| public paths | - | only `/v1/ingest`, `/v1/services`, `/healthz`, `/guard.js` (everything else 404) |
| access logs | none (uvicorn access log off) | none (Caddy and uvicorn); Docker logs capped at 3 x 10 MB per service |
| Grafana, trace page `/ui` | 127.0.0.1 | 127.0.0.1 only: reach them through an SSH tunnel |
| Postgres, Prometheus, Loki | 127.0.0.1 ports | **no host ports at all** |
| secrets | generated `.env` | `.env.prod`, required (the stack refuses to start without them) |
| restarts | no | `restart: unless-stopped` |
| retention | Postgres job only | Postgres job + Loki 7 d + Prometheus 30 d (all configurable) |

## 1. Prepare
1. Point a DNS record (e.g. `llmops.example.com`) at the server. Open ports **80 and 443** in the
   firewall, and nothing else besides SSH. Caddy needs port 80 for the Let's Encrypt challenge
   and redirects it to HTTPS.
2. Clone the repo on the server and create the secrets file:
   ```bash
   cp .env.prod.example .env.prod      # git-ignored
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # run 3x: API key + 2 passwords
   ```
   Set `LLMOPS_DOMAIN`, `LLMOPS_API_KEY`, `LLMOPS_POSTGRES_PASSWORD`,
   `LLMOPS_GRAFANA_ADMIN_PASSWORD`.

## 2. Start
```bash
docker compose --env-file .env.prod -f docker/docker-compose.prod.yml up -d --build --wait
curl https://llmops.example.com/healthz          # {"status":"ok"} with a valid certificate
```
The first start may take a minute while Caddy gets the certificate.

## 3. Point your apps at it
```bash
LLMOPS_URL=https://llmops.example.com
LLMOPS_API_KEY=<the key from .env.prod>
LLMOPS_SERVICE=my-app
LLMOPS_ENV=prod
```
then `llmops doctor --service my-app` from a machine with the same env vars. Ingest without the
key is rejected with 401.

## 4. Open Grafana and the trace page
They are bound to the server's loopback interface only. Tunnel both ports:
```bash
ssh -N -L 3000:127.0.0.1:3000 -L 8765:127.0.0.1:8765 you@llmops.example.com
```
Grafana is then at http://127.0.0.1:3000 (user `admin`) and its trace links
(`LLMOPS_TRACE_UI_URL`, default http://127.0.0.1:8765) open the trace page through the same
tunnel. Without `llmops password` the trace page has no sign-in, so do not publish it. If you need browser access
without SSH, put Grafana behind your SSO / VPN; do not add `/ui` to the Caddy public paths.

## Click timing behind Caddy (Guard)
Caddy serves `/guard.js` and the reports. Caddy has a fixed address (`LLMOPS_CADDY_IP`, default `172.29.53.10`, in the
network `LLMOPS_NET_SUBNET`, default `172.29.0.0/16`; change both if they clash with your networks) and the server
trusts `X-Forwarded-For` from that address only, so every visitor keeps their own id. Set `LLMOPS_GUARD_SALT` in
`.env.prod` to the same value as in your apps. `LLMOPS_GUARD_BROWSER_RULES`, `LLMOPS_GUARD_CONFIG` (a path inside the
container: mount the file) and `LLMOPS_BEACON_ALLOWED_ORIGINS` are passed through as well.

## Alerts
`docker/prometheus/alerts.yml` is loaded by Prometheus (dev and prod):

| alert | fires when | for |
|---|---|---|
| `LlmopsHighErrorRate` | > 5 % of a service's requests are 5xx (and > 0.1 req/s) | 5 m |
| `LlmopsLlmCostSpike` | LLM spend in the last hour > 3x the hourly average of the last day, and > $1 | 15 m |
| `LlmopsEvalScoreDrop` | online eval mean (30 m) < 80 % of the previous day's mean, per evaluator | 15 m |
| `LlmopsIngestDown` | Prometheus cannot scrape the ingest server | 2 m |

Thresholds are plain numbers in that file: edit them and `docker compose ... restart prometheus`.
See firing alerts in Grafana (**Alerting -> Alert rules**, the data-source-managed rules of
Prometheus). Prometheus itself has no host port; to query it directly use
`docker compose --env-file .env.prod -f docker/docker-compose.prod.yml exec prometheus wget -qO- localhost:9090/api/v1/alerts`.
**Notifications** (email, Slack, PagerDuty) need a receiver: either add an Alertmanager service
and an `alerting:` block to `prometheus.yml`, or create Grafana alert rules with contact points.
Neither is preconfigured, because they need your credentials.

## Retention
| data | kept | setting |
|---|---|---|
| spans (Postgres) | 7 days | `LLMOPS_RETENTION_SPANS_DAYS` |
| LLM calls, tasks, eval scores (Postgres) | 90 days | `LLMOPS_RETENTION_DAYS` |
| logs (Loki) | 7 days | `LLMOPS_LOG_RETENTION` (e.g. `336h`) |
| metrics (Prometheus) | 30 days | `LLMOPS_METRICS_RETENTION` (e.g. `90d`) |

The Postgres job runs inside the ingest server once at start and then daily
(`LLMOPS_RETENTION_INTERVAL_S`, `0` = off). To run it from cron instead:
```bash
docker compose --env-file .env.prod -f docker/docker-compose.prod.yml exec -T llmops-server \
  python -m llmops_server.retention --once
```

## Backups and upgrades
```bash
# backup Postgres (traces, LLM calls, evals)
docker compose --env-file .env.prod -f docker/docker-compose.prod.yml exec -T postgres \
  pg_dump -U llmops llmops | gzip > llmops-$(date +%F).sql.gz
# upgrade: pull, rebuild, restart (migrations run automatically at server start)
git pull && docker compose --env-file .env.prod -f docker/docker-compose.prod.yml up -d --build --wait
```

## What CI proves (`prod` job)
`scripts/ci_prod_check.py` starts this compose with `LLMOPS_DOMAIN=localhost` (Caddy uses its
local CA) and checks:
- HTTPS works, verified against Caddy's root certificate
- ingest without a key or with a wrong key returns 401; with the key, 202
- HTTP redirects to HTTPS
- `/ui`, `/metrics` and Grafana paths return 404 publicly
- Postgres, Prometheus and Loki publish no host ports; Grafana and the server bind to 127.0.0.1
- all four alert rules are loaded and healthy, and `promtool check rules` passes
- the retention job runs
- `/guard.js` and a click-timing report go through Caddy; the stored visitor id comes from the visitor's address
  (X-Forwarded-For, trusted from Caddy's fixed address only), not Caddy's; `LLMOPS_GUARD_SALT` reaches the server;
  no access log line mentions `/v1/ingest`
