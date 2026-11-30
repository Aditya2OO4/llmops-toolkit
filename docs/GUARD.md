# Guard: notify-only detection of unusual behavior

Status: G0-G3 built (GUARD-006..009 ship off by default; G2 measured them, G3 added email and webhook notifications). Do not build a new G phase before the owner says "go".
It reuses the insights machinery in `docs/INSIGHTS.md` (same finding shape, fingerprint dedupe, auto-resolve, snooze,
"How we decided"). Guard adds new rules and one new data source: a tiny optional browser script.

## 0. Principles (these outrank any rule below)
- **Notify only. Never block, slow down, rate-limit or change a response.** A wrong block hurts a real person; a wrong
  notification costs a glance.
- **Say "unusual", never "AI agent" or "bot"**, unless the client declares itself (for example a user-agent such as
  `ChatGPT-User`, or a verified signed request). Wording matches confidence: Declared / Looks automated / Unusual.
- **Alert on what changed or what succeeded, not on every probe.** Public apps get scanned all day. A 404 on `/wp-login.php`
  is noise. A 200 on `/admin` is a finding.
- **Every finding shows its numbers and has a next step and an "Ignore this client" button.** Ignoring is how users teach
  the product what is normal.
- **Humans we must not flag:** screen-reader and switch-device users, keyboard-only users, people using password managers
  or autofill, power users with shortcuts, people on slow or flaky networks, your own team and your own monitors.
  Any behavior rule must have a test proving these do not fire it.
- **Honest about uncertainty (P10).** No score claims certainty. Evidence is shown, not a verdict on a person.

## 1. Two kinds of signal

### 1a. Server-side signals (no new script needed)
**Contract gap to check first (G0 audit):** these signals need a per-request client identifier. If request events in
`docs/EVENT_CONTRACT.md` do not already carry one, G0 proposes an ADDITIVE OPTIONAL field (for example `client` = salted hash
computed inside the SDK from IP prefix + user-agent, plus `ua_family`), with a contract version bump and owner approval.
The SDK must compute the hash itself so raw IPs never leave the host app, must stay non-blocking, and old SDK versions
without the field must keep working (rules needing it stay silent).
Computed from request events the SDK already sends. A "client" is a keyed hash of
(IP prefix, user-agent, optional session cookie id), salted per app. Raw IPs are not stored in the product DB beyond
the retention window in Section 6.
- requests per minute per client versus that client's own usual and versus all clients
- distinct routes touched per minute (crawling breadth)
- sensitive route touched (`guard.yaml` list, defaults: `/admin`, `/.env`, `/api/internal`, `/export`, `/delete`) and the status returned
- declared automated user-agent (known list, versioned in `llmops_server/guard/agents.yaml`)
- LLM input contains injection-style phrases ("ignore previous instructions", "reveal your system prompt") AND the response
  differed from the usual pattern (refusal missing, system text echoed)
- LLM output contains something shaped like a secret (key prefixes, long high-entropy tokens) or personal data (email, phone, card-shaped digits)

### 1b. Browser-side behavior signals (new: the "interaction timing" beacon)
Needed for click speed and navigation speed. The Python SDK cannot see clicks, so this is a separate, **optional**,
under-5-KB script (`guard.js`, served by `llmops-server`, self-hosted, no third-party calls) that the app owner adds to
their pages. It sends only timing numbers, once every 10 s and on page hide, to `POST /v1/ingest` as a new event type
`interaction` (a contract addition: needs owner approval and an `EVENT_CONTRACT.md` version bump).

What it measures, per page view (no text, no key contents, no form values, no coordinates trail, no page content):

| Field | Meaning |
|---|---|
| `ms_to_first_action` | page load to first click/tap/key |
| `click_gap_ms_p10`, `click_gap_ms_median` | time between consecutive clicks/taps (10th percentile and median) |
| `clicks`, `keys` | counts only |
| `pages_per_min` | navigations in the last minute within the session |
| `nav_gap_ms_min` | shortest time between two page loads in the session |
| `form_fill_ms` | first focus to submit for a form; `chars_per_s` is NOT collected |
| `form_fields`, `autofill` | (G1 addition) number of fields that received input before the form was sent (G2: not the total, so tabbing through a form is not "filling" it); whether autofill, paste or drop was seen. Counts and a flag only |
| `pointer_moved_before_click` | boolean: did a pointer move event precede the click |
| `scrolled_before_click` | boolean |
| `untrusted_events` | count of events with `isTrusted === false` (script-dispatched) |
| `touch` / `mouse` / `keyboard_only` | input mode, so rules can compare like with like |

Rules compare against the **same input mode and same page**, never against a single global "human speed".

## 2. Click and navigation speed: what it can and cannot tell you
- Fast clicking is a real signal. A person rarely makes 10 clicks in 2 seconds, loads 30 pages in a minute, or fills a
  12-field form in under 1 second. Scripts and agent-driven browsers often do.
- It is **not proof**. Browser automation can add human-like delays and mouse paths; agents that call your API directly
  never touch the page, so the beacon never fires (server-side rules cover them). Autofill, password managers, keyboard
  shortcuts and assistive tech can look fast or "pointerless" and are legitimate.
- Therefore: speed rules use **combinations** (two or more weak signals) or a **large deviation from the app's own usual**,
  and they produce `look` or `fyi`, never `action`.
- `isTrusted === false` alone is only a medium signal: some legitimate extensions dispatch synthetic events, and
  CDP-driven browsers produce trusted events. Treat it as one ingredient.

## 3. Rules v1  (ids continue the INSIGHTS style; thresholds are heuristics in `guard.yaml`, tuned by tests)

| Id | Detects | Condition (default) | Severity | Data |
|---|---|---|---|---|
| GUARD-001 | Request-rate spike from one client | client req/min >= 10x its own 7-day usual (or >= 20x app median if new) AND >= 100 requests in 5 min | look | server |
| GUARD-002 | Sensitive route reached | sensitive route returned 2xx/3xx to a client not seen on it before, or not on the allow list | action | server |
| GUARD-003 | Declared automated client | known AI/automation user-agent seen, grouped per day | fyi | server |
| GUARD-004 | Prompt-injection attempt that worked | injection phrase in LLM input AND (system text echoed OR expected refusal missing) | action | server |
| GUARD-005 | Secret or personal data in AI output | output matches secret/PII patterns (masked in the finding) | action | server |
| GUARD-006 | Faster than a person can click | `click_gap_ms_p10` < 120 ms over >= 8 clicks, same input mode, AND not keyboard_only | look | browser |
| GUARD-007 | Pages loaded faster than a person can read | `nav_gap_ms_min` < 400 ms AND `pages_per_min` >= 30 | look | browser |
| GUARD-008 | Form filled instantly | `form_fill_ms` < 800 for forms with >= 5 fields, no autofill signal | fyi | browser |
| GUARD-009 | Several weak signals together | >= 2 of GUARD-006/007/008, `untrusted_events > 0`, no pointer movement before clicks, from the same client within 10 min | look (action if it also touched a sensitive route) | both |

All thresholds above are starting guesses. Phase G2 must include a replay test with recorded human-like and scripted
sessions (Playwright with and without humanized delays) and report the false-positive and miss rates it measured. If it
cannot measure them, it says so and ships the rules disabled by default.

## 4. Finding example
```json
{
  "rule_id": "GUARD-009", "severity": "look",
  "title": "One visitor is moving much faster than people usually do",
  "why_it_matters": "It may be a script or an automated assistant. Nothing was blocked.",
  "what_to_check": ["See what this visitor opened", "If it is you or a tool you use, choose Ignore this client", "If it reached a private page, check who should have access"],
  "evidence": { "numbers": {"clicks": 41, "median_gap_ms": 90, "pages_per_min": 52, "usual_pages_per_min": 3, "untrusted_events": 12},
                "links": [{"kind":"requests","label":"See this visitor's requests","query":{"client":"c_9f3a"}}] },
  "how_decided": "Between clicks this visitor waited about 0.09 s; people usually wait 0.5 s or more. It opened 52 pages in a minute; usual is 3. Two or more signals together, so we flagged it. We cannot tell if it is a person, a script, or an AI assistant."
}
```
Wording follows `docs/PRODUCT_UX.md` Section 8 (plain words, no "bot score", no "anomaly").

## 5. UI
- New Attention filter chip "Unusual visitors" (same screen as other findings; no new top-level screen in v1).
- Finding detail adds: the visitor's timeline (requests and, if the beacon is on, interaction timing as a simple strip),
  "Ignore this client" (permanent, reversible in Advanced), "Mark as expected" for a sensitive-route finding.
- Setup gets an optional step 4: "Also watch how visitors click (optional)" with the one-line `<script>` and a plain
  statement of what is and is not collected.
- If the beacon is off, speed rules show as "Turn on click tracking to check this" rather than silently doing nothing (P8).

## 6. Privacy and safety (required, not optional)
- Collect timing only. No keystroke contents, no form values, no screen recording, no mouse trails.
- Client id is a salted hash; raw IP/UA are kept only for `GUARD_RAW_RETENTION_HOURS` (default 24) then dropped.
- Respect Do Not Track / Global Privacy Control: the script does nothing when either is set.
- Docs tell app owners they may need a notice or consent under local law (GDPR/DPDP-style rules) for visitors; the
  product does not give legal advice.
- Secrets found in AI output are masked in storage (first 4 chars + length), never stored in full.
- Notification channels (email, webhook) are a separate setting (built in G3, off until configured, see `docs/ui-review/G3.md`); the UI always shows findings.

## 7. Phases (after U7; each needs the owner's "go")
- **G0 Server-side rules:** GUARD-001..005, `guard.yaml`, client hashing, ignore-client, Attention chip, unit tests per rule
  (fires / not fires / below minimum / ignored client / humans-we-must-not-flag cases), scenario fixture `unusual-visitors`.
  CI proves: findings appear for a scripted burst against the demo app, and not for normal demo traffic.
- **G1 Browser beacon:** `guard.js`, `interaction` event type (contract bump), GUARD-006..008, setup step 4, privacy behavior tests
  (DNT/GPC honored, no content collected, size < 5 KB in CI).
- **G2 Combined signals + measurement:** GUARD-009, Playwright replay corpus (plain, humanized, keyboard-only, assistive-tech
  simulation), measured false-positive/miss report in `docs/ui-review/G2.md`.
- **G3 Notifications:** email + webhook, daily digest for `fyi`, quiet hours. Needs alert settings screen.

## 8. Not in v1 (log under Ideas in `DECISIONS.md`)
Blocking or challenging visitors, CAPTCHA, device attestation, IP reputation feeds, ML scoring, signed-agent (Web Bot Auth)
verification, per-user (logged-in) behavior baselines.

## 10. G2 as built
- GUARD-009: at least 2 of {fast clicks, fast pages, instant form, script-made events, clicks without pointer movement (mouse only)} from one visitor within 10 minutes; `look`, or `action` if the visitor also reached a private page. Off by default with 006..008.
- Replay corpus and measured rates: `docs/ui-review/G2.md` (regenerated by the `guard-replay` CI job).

## 9. G1 as built
- `guard.js` is served by the server at `/guard.js` (under 5 KB, no build step); `data-service`, `data-env`, `data-key` attributes.
- Transport is `POST /v1/ingest?key=<beacon key>` as `text/plain` via `sendBeacon`, not a Bearer header: a page cannot hide a secret. See `docs/EVENT_CONTRACT.md` "interaction".
- The server sees the visitor's IP on that request (it is the destination of the browser's request). It hashes it with `LLMOPS_GUARD_SALT` at once and never writes it to its database. The shipped stacks also write no access log for it (uvicorn's access log is off, Caddy has none, Docker logs are size-capped; review-1 F-004). A proxy, load balancer or host log you add in front of the server may still record it: check those yourself.
- GUARD-006..008 are `enabled: false` in `guard.yaml`; `LLMOPS_GUARD_BROWSER_RULES=true` turns them on. GUARD-006 skips a page and input mode where at least half of the visitors click that fast.
