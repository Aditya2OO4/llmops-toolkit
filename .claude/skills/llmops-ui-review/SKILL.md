---
name: llmops-ui-review
description: Use after changing any llmops-toolkit UI screen and before reporting a UI phase done - renders screenshots, looks at them, and checks them against the product principles (5-second test, plain language, one question per screen, accessibility, dark mode, mobile). Produces a short findings file and fixes the issues.
---

# llmops UI review

A UI phase is not done because the tests pass. It is done when the screens
look right and a stranger could understand them. You must actually look at the pictures.

## Procedure
1. Generate screenshots: `cd ui && npm run shots`. Output: `ui/shots/<screen>-<scenario>-<theme>-<width>.png`
   (widths 390, 768, 1280; themes light and dark). If Playwright cannot run in your sandbox, say so plainly,
   rely on the CI artifact `ui-screenshots`, and do NOT claim visual verification.
2. Open each relevant PNG with the Read tool. Review at least: the touched screens, in `healthy` and one problem
   scenario, light and dark, at 390 and 1280.
3. Apply the checklist below. Write findings to `docs/ui-review/<phase>.md` as a table: screen, check, result (pass/fix/accepted), note.
4. Fix every "fix" item, regenerate screenshots, look again. Maximum 3 rounds; then report what remains and why.

## Checklist
**Answer test (P1, P2, P10)**
- **Wrapper test:** could this screen be rebuilt by embedding Grafana panels or a generic metrics table? If yes, it fails. It must give an answer, a plain-language explanation or a next step that Grafana does not.
- Cover everything except the first viewport. In 5 seconds, can you state this screen's answer? Write that answer in the findings file.
- Is the title a question? Is there exactly one verdict or answer sentence before the evidence?
- Are values that are approximate marked "about"? Is there a comparison next to each number (P5)?

**Language (P3)**
- Scan every visible string for banned terms in `docs/PRODUCT_UX.md` Section 8 (error rate, latency, p50, p95, trace, span, TTFT, service, baseline, label, series...). None above "Details".
- Sentence case. Buttons name their action. Errors say what happened and what to do.

**Calm and hierarchy (P4, P6)**
- Is anything red or amber that the person cannot act on? Does every problem have a next step and an evidence link?
- Is there one clear primary action per screen? Is there more than one emphasized element competing with the verdict?

**Design system**
- Only token colors, scale sizes, spacing scale. No generic tells (`docs/DESIGN_SYSTEM.md` Section 10).
- Vitals are open blocks, not a grid of identical boxed cards. The Pulse appears only where specified.

**Robustness**
- Dark mode: text readable, status icons visible, no pure-white blocks. 390 px: no horizontal scroll, tap targets >= 44 px, rail became the tab bar.
- Empty, loading, error and `silent` scenarios exist and say what to do next (P8).
- Focus ring visible when tabbing; reduced motion respected (check the CSS, you cannot see motion in a PNG).

## Output
End your report with a one-line verdict per screen: `Overview: pass`, or `Overview: 2 fixes done, 1 accepted (reason)`.
Be critical. A review that finds nothing is probably not looking.
