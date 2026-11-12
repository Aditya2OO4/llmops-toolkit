# App map (track A) - UI review

Reviewed 2026-11-12 with the `llmops-ui-review` skill. Screenshots rendered with Playwright from the mock build
(`npx playwright test e2e/shots.spec.ts --grep @shots -g "shot map"`, 32 images: `healthy`, `degraded`, `error`, and the
`?map=big` shape; light and dark; 320, 390, 768, 1280 px). Looked at: healthy light 1280, healthy dark 390, degraded light 390 and
1280, degraded dark 1280, big light 1280, error light 1280. One review round, then fixes, then looked again.

**The 5-second answer (everything but the first screenful covered):** "job-hunter has 7 steps. Most of the time goes to
score_resume, which asks the AI model." In `degraded` a third sentence names the problem: "POST /apply is failing: 12 of every 100
calls failed." A stranger can say where the time goes without reading any numbers.

**Wrapper test:** passes. The answer sentence, the "what starts what" shape, the where-it-lives-in-your-code panel and the links to
failed requests are not something embedded Grafana panels give; the page is built from steps, not metrics.

| Screen / state | Check | Result | Note |
|---|---|---|---|
| App map, healthy, desktop | answer first, title is a question | pass | one lead sentence, one bold answer sentence, then the picture |
| App map, picture | direction of the arrows | **fix, done** | lines were faint and had no arrowheads, so "what starts what" was unclear. Now darker, with arrowheads; the line of the open step turns accent colour |
| App map, picture, failing step | wording | **fix, done** | showed "Failed: 67 failed" (the word twice). Now icon + "67 failed": still not colour alone |
| App map, list rows | accessible name | **fix, done** | axe: name did not contain the visible text (the whole row was one button). Now only the step's name is in the button, the facts are beside it and read as its description; the button's `::after` makes the whole row clickable |
| App map, picture | landmarks | **fix, done** | two regions had the same name (section and scroller). Section heading is now "Your steps and what starts what" |
| copy | banned words (`lint:copy`) | **fix, done** | "service", "span", "label" had slipped into first drafts; the code snippet moved out of the copy module |
| App map, degraded | calm (P4) | pass | red only on the step that is failing now (icon, word and border); cost and slowness use bar length and text |
| App map, 390 px | no sideways scroll, rail became the tab bar | pass | the picture is not offered below 768 px (the list is), so nothing scrolls sideways |
| App map, 390 px | tap targets | accepted | the whole row is the target (about 100 px tall). The Show switch uses the same segment size as the range switch (existing control) |
| App map, dark | readable, icons visible, no white blocks | pass | failing boxes keep a visible border and icon |
| App map, big (60 shown of 80) | readable at size | accepted | above 40 steps the list is the default and says "20 more steps are not shown"; the picture, if chosen, shows the 25 most important and offers the list. A 60-row page is long by design: the list is the base view, ranked, with the same facts per row |
| App map, error | next step | pass | same `States` component and wording as the other screens |
| App map, empty / learning / endpoints only / old toolkit | say what to do next (P8) | pass | covered by unit and browser tests (empty goes to Setup; learning makes no claims; endpoints only shows `lo.span`; old toolkit says to update) |
| focus and motion | focus ring, reduced motion | pass | focus ring comes from the global rule; no animation or transition is defined on this screen |
| Request story | new link per step | pass | "See this step on the app map" with the step in its accessible name; story axe checks pass in both themes at three widths |

Verdicts:
- App map: 5 fixes done, 2 accepted (reasons above).
- Request story (new link): pass.
