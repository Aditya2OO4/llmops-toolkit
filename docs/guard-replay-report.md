# G2 replay report: measured false-positive and miss rates

30 sessions per profile, driven through real Chromium against the real `guard.js`; each judged alone among 12 ordinary visitors by GUARD-006..009 with the thresholds in `llmops_server/guard/guard.yaml`. The people are simulations (real browser events, simulated time).

## Scripted visitors (we want them noticed): miss rate = 1 - noticed

| Profile | What it does | Sessions | Noticed | Miss rate | 006 | 007 | 008 | 009 |
|---|---|---|---|---|---|---|---|---|
| script-fast-clicks | Playwright mouse.click in a loop, 15-70 ms apart (real, trusted events) | 30 | 100.0% | 0.0% | 100.0% | 0.0% | 0.0% | 0.0% |
| script-synthetic-clicks | element.dispatchEvent(new MouseEvent('click')) in a loop, 20-80 ms apart (script-made events) | 30 | 100.0% | 0.0% | 100.0% | 0.0% | 0.0% | 100.0% |
| script-page-crawler | page.goto through 36-50 pages as fast as they load (real time) | 30 | 100.0% | 0.0% | 0.0% | 100.0% | 0.0% | 0.0% |
| script-instant-form | page.fill on every field, then submit (Playwright's own fill) | 30 | 100.0% | 0.0% | 0.0% | 0.0% | 100.0% | 0.0% |
| script-set-values-form | sets input.value and fires a plain input event, then submits (common in scrapers) | 30 | 0.0% | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| script-humanized | automation that adds human-like delays (0.5-2 s) and mouse paths: NOT detectable by design | 30 | 0.0% | 100.0% | 0.0% | 0.0% | 0.0% | 0.0% |

## People (we must not bother them): false-positive rate

| Profile | What it does | Sessions | Flagged | False-positive rate | 95% upper bound | 006 | 007 | 008 | 009 |
|---|---|---|---|---|---|---|---|---|---|
| human-plain | mouse user: 10-18 clicks 0.5-2.5 s apart, scrolls, then types a form by hand | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| human-power-user | fast mouse user: 12-20 clicks 0.25-0.5 s apart | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| human-double-clicker | double-clicks everything: pairs 110-220 ms apart, 0.6-1.8 s between pairs | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| human-keyboard-only (protected) | Tab and Enter/Space only, 40-200 ms per key (trusted keyboard events) | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| human-screen-reader (protected) | assistive technology activating controls: element.click() with no pointer, 30-120 ms apart | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| human-autofill (protected) | browser autofill: every field replaced at once (insertReplacementText), submit within 0.3 s | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| human-password-manager (protected) | password manager: sets values and fires a plain input event (no inputType), submits at once | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| human-touch (protected) | phone user: 10-16 taps 0.12-0.45 s apart | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| human-reader | reads: 6-10 pages 3-9 s apart | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| human-busy-browser | heavy user: 12-20 page loads 1.5-5 s apart, clicks 0.3-0.9 s apart on each | 30 | 0 | 0.0% | 10.0% | 0.0% | 0.0% | 0.0% | 0.0% |

**All people together:** 0 of 300 flagged = 0.0% (95% upper bound 1.0%). Gate: at most 2%.

## How to read this
- A miss is not a bug when it is listed as undetectable (`script-humanized`): automation that behaves like a person looks like one.
- Zero false positives here does not mean zero on real traffic: real people are more varied than these profiles.
- The browser rules ship switched off. This report is the evidence for the owner's decision to switch them on.

## What the replay found and what is still weak
- **Fixed after the first run:** a keyboard-only user tabbing quickly through a form was flagged by GUARD-008, because `guard.js` counted every field in the form. It now counts only fields that received input (`form_fields`), so tabbing through is not filling.
- **Not detectable, by design:** `script-humanized` (delays and mouse paths like a person) and `script-set-values-form` (sets values and fires a plain input event; to the browser that is a password manager). The server-side rules (GUARD-001..005) cover scripts that behave like people but send many requests.
- **Thin margin:** `human-double-clicker` has a 10th-percentile gap of about 130 ms against a 120 ms threshold. Someone who double-clicks faster would be flagged by GUARD-006 alone. 009 needs two signs, so it does not fire for them.

## Gate
- Protected people (keyboard-only, screen-reader, autofill, password manager, touch) are never flagged.
- At most 2% of all people are flagged.
- The plain scripts (script-fast-clicks, script-synthetic-clicks, script-page-crawler) are noticed at least 90% of the time.

**Result: PASS**
