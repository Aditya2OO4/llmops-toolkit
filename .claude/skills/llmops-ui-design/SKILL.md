---
name: llmops-ui-design
description: Use for ANY work on the llmops-toolkit product UI in the ui/ folder - building or changing a screen, component, chart, style, copy, empty or error state, or fixture. Applies the answer-first, plain-language design rules and the design tokens so the UI stays simple for beginners and never drifts into a generic Grafana-style dashboard.
---

# llmops UI design

This product is NOT a dashboard builder. It answers four questions for people
who do not know monitoring jargon: Is my app OK? What should I fix first?
Where do my time and money go? Did my change make answers better or worse?

## Read first (only what the task needs; PRODUCT_UX and DESIGN_SYSTEM always)
1. `docs/PRODUCT_UX.md` - principles P1-P10, screens, voice, glossary
2. `docs/DESIGN_SYSTEM.md` - tokens, type, components, motion, charts, a11y, tells to avoid
3. `docs/UI_API.md` - data shapes (never invent fields; extend the contract with approval)
4. `docs/INSIGHTS.md` - when working on Needs attention or the verdict
5. `docs/UI_ARCHITECTURE.md` - folders, stack, mock mode, budgets

## Hard rules
1. The screen title is a question, and the first viewport answers it in one sentence (P1, P2).
2. At most four headline numbers above the fold. Every number shows its comparison (P5).
3. No jargon outside "Details" and Advanced. All strings live in `ui/src/copy/en.ts`; run `npm run lint:copy` (P3).
4. Tokens only: no raw hex, px or font values in components. If a token is missing, add it to `tokens.css` and `docs/DESIGN_SYSTEM.md` together.
5. Status = icon + word + color, never color alone. Amber and red only when the person can act (P4).
6. Every problem shows a next step and links to evidence (P6).
7. Build every state: loading (skeleton, no layout shift), empty, error, healthy, degraded, silent, no-data (P8).
8. All data comes through `ui/src/api` using the generated types. Fixtures cover all seven scenarios.
9. Motion only for user actions and the Pulse's newest tick; honor `prefers-reduced-motion`.
10. Keyboard operable, visible focus, axe clean, works at 320 px and 200% zoom.
11. Do not add features, screens, charts or numbers that are not in `docs/PRODUCT_UX.md`. Put ideas in `DECISIONS.md` under Ideas.
12. Avoid the generic tells listed in `docs/DESIGN_SYSTEM.md` Section 10.

## Procedure for every UI task
1. Write the screen's question and its one-sentence answer at the top of `docs/ui-review/<phase>.md`.
2. Check or add fixtures in `ui/src/mocks/scenarios` for the states the task touches.
3. Implement with components from the design system; build new components once, with all states.
4. Add or update tests: component states with Vitest, flows with Playwright, axe in e2e.
5. Run `npm run typecheck && npm run lint && npm run lint:copy && npm test -- --run && npm run build`.
6. Run the **llmops-ui-review** skill. Do not report a UI phase done before it has run and its findings are fixed.

## When in doubt
Remove something instead of adding it. If a number or chart does not help answer the screen's question, move it into "Details".
If a request conflicts with a principle, say which principle (P1-P10) and propose an alternative instead of silently complying.
