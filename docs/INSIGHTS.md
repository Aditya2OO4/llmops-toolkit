# Insights engine (the "Needs attention" brain)

This is what turns data into answers. It is deterministic and rule-based in v1:
**no LLM involved**, no black box. Each flag shows the numbers behind it (PRODUCT_UX P10).
Thresholds are heuristics, configurable in `insights.yaml`, and tuned by tests, not by feel.

## 1. How it runs
- A background evaluator in `llmops_server` runs every 60 s per (app, environment), reading `minute_rollups`,
  `route_rollups`, `logs`, `llm_calls`, `tasks`, `eval_scores` in Postgres (conceptual names; use the repo's real table names,
  see `docs/UI_ARCHITECTURE.md` Section 2).
- Each rule returns zero or more **findings**. A finding is upserted into the `insights` table by `fingerprint`
  (`rule_id + app + env + subject`), so the same problem is one item that updates, not a stream of duplicates.
- A finding that stops matching for 10 consecutive minutes is marked `resolved` automatically.
- Snooze (24 h) sets `snoozed_until`; a snoozed finding is hidden but still evaluated, and re-appears if it escalates in severity.
- Minimum sample sizes prevent noisy flags on tiny traffic. Below minimum, the rule stays silent.
- Baseline = the same app and environment over the previous 7 days at the same hour of day when at least 3 days exist,
  otherwise the previous 24 hours. If neither exists, rules that need a baseline stay silent and the UI says
  "Needs more traffic to compare with usual".

## 2. Finding shape
```json
{
  "id": "ins_01J...", "rule_id": "ERR-001", "app": "job-hunter", "env": "prod",
  "severity": "action",                // action | look | fyi   (UI words: Needs action / Worth a look / FYI)
  "status": "open",                    // open | resolved
  "first_seen": 1760000000.0, "last_seen": 1760000600.0, "snoozed_until": null,
  "title": "8 of every 100 requests to /apply are failing",
  "why_it_matters": "Users are seeing errors on this route.",
  "what_to_check": ["Open a failed request and read its story", "Look at the newest error message in the logs", "Check whether it started after a deploy or prompt change"],
  "evidence": { "numbers": {"error_rate": 0.08, "baseline": 0.004, "window_min": 15, "requests": 212},
                "links": [{"kind":"requests","label":"See failed requests","query":{"tab":"failed","route":"/apply"}}] },
  "how_decided": "Failure rate over the last 15 minutes (8.0%) is at least 2% and at least 3 times the usual (0.4%), with 212 requests."
}
```
Titles and text are produced by templates in `llmops_server/insights/templates.py` using the glossary in `docs/PRODUCT_UX.md` Section 8
(no jargon). Numbers are rounded for humans ("8 of every 100", "2.4 times").

## 3. Rules v1  (`requires` = backend phase that supplies the data)

| Id | Detects | Condition (default) | Severity | requires |
|---|---|---|---|---|
| ERR-001 | Failing requests on a route | 5xx rate over 15 min >= 2% AND >= 3x baseline AND >= 20 requests | action (>= 10%: critical wording) / look otherwise | 4 |
| ERR-002 | New error message | log ERROR whose normalized fingerprint (numbers, ids, hashes masked) was first seen < 1 h ago, >= 3 times | look | 4 |
| SLOW-001 | Slow route | route "slowest 1 in 20" (p95, from buckets) over 15 min >= 2x baseline AND >= 1 s AND >= 30 requests | look | 4 |
| SLOW-002 | Where the waiting is | among slowest 5% requests in 15 min, >= 70% of time inside llm steps | fyi | 6 |
| LLM-001 | AI provider rate limits | llm error `rate_limit` >= 5% of calls over 15 min, >= 10 calls | look | 6 |
| LLM-002 | AI timeouts | llm error `timeout` >= 3% of calls over 15 min, >= 10 calls | look | 6 |
| COST-001 | Spend spike | cost over last 60 min >= 2x baseline for that hour AND >= $0.50 more | look | 6 |
| COST-002 | Prompt got bigger | avg input tokens over 60 min >= 1.3x previous 24 h | fyi | 6 |
| QUAL-001 | Quality dropped between versions | for any evaluator, mean `value` of newest prompt_version is >= 0.05 below the previous one, both with >= 20 cases | action | 8 |
| QUAL-002 | Live quality drifting | online eval rolling 60 min mean >= 0.10 below the 7-day mean, >= 20 samples | look | 12 |
| TASK-001 | Background jobs failing | failure share over 15 min >= 5% AND >= 10 tasks | look | 5 |
| TASK-002 | Queue backing up | queue depth rose across 10 consecutive polls AND >= 100 | look | 5 |
| SILENT-001 | App went quiet | app had events in the previous 24 h, none for >= 10 min | action | 3 |
| SETUP-001 | Not connected yet | no events ever received | fyi (Overview shows `no_data` instead) | 2 |

Rules whose `requires` phase is not built yet are registered but disabled (`enabled: false`), and show no UI.

## 4. Overview verdict
Computed from open, non-snoozed findings: any `action` finding with critical wording or SILENT-001 -> `critical`/`silent`;
any other `action` or `look` -> `attention`; none -> `ok`; no events ever -> `no_data`.
The headline uses the most severe, then most recent, finding's title.

## 5. Vitals (Overview numbers), computed from rollups
- Reliability = 1 - (5xx / total requests), in the selected range; comparison = previous equal range.
- Speed = typical (p50) and "slowest 1 in 20" (p95) from histogram buckets, marked "about"; comparison = baseline.
- AI spend = sum of `cost_usd`; per-request = cost / requests; comparison = baseline for the same range length.
- Answer quality = latest eval run mean (0-100 = value x 100) for the selected app; comparison = previous prompt version.
  `null` when no eval data exists (the UI shows "Not measured yet").

## 6. Testing requirements
Every rule has unit tests with synthetic rollups for: fires, does not fire, below minimum sample, no baseline,
severity escalation, auto-resolve after 10 quiet minutes, snooze behavior, and dedupe by fingerprint.
A scenario test per fixture (`degraded`, `cost-spike`, `quality-regression`, `silent`) asserts the exact set of findings.
Ideas for smarter detection (seasonality, LLM-written explanations) are NOT v1; log them in `DECISIONS.md` under Ideas.
