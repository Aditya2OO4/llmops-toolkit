# Design system

Implemented in `ui/src/styles/tokens.css` and nowhere else: components use
tokens only, never raw hex or pixel values. Contrast ratios below were
computed and pass WCAG AA (4.5:1 for text) in both themes.

## 1. Concept

**A calm instrument, not a cockpit.** Quiet neutral surfaces, generous space,
one confident sentence per screen, one signature element (the Pulse, see
`docs/PRODUCT_UX.md` Section 4). Boldness is spent in exactly one place: the
verdict sentence and the Pulse, set together on one field whose tint is the
status (the hero). Everything else is disciplined and plain. Motion and depth
are allowed (Sections 4 and 6, revised 2026-11-14) but stay purposeful: they
answer an action, reveal a screen once, or show that data is live.

## 2. Color tokens

| Token | Light | Dark | Use |
|---|---|---|---|
| `--frame` / `--bg` | #ECEEE8 | #060808 | the tinted chrome: rail and window edge |
| `--sheet` | #FBFBF9 | #0C0F10 | the sheet every screen sits on |
| `--surface` | #FFFFFF | #131718 | raised panels, controls, popovers on the sheet |
| `--ink` | #16181A | #F2F5F0 | primary text |
| `--muted` | #5A6168 | #9AA29F | secondary text, comparisons |
| `--line` | #DCE0DA | #232829 | dividers, borders |
| `--accent` | #0B6B5D | #5FD6C0 | links, primary button, focus ring |
| `--good` | #1A7548 | #52C48A | healthy / better |
| `--warn` | #8F5B00 | #E3B04B | slow / worth a look |
| `--bad` | #B02A2A | #F0746B | failing / needs action / worse |
| `--info` | #2A5AA0 | #7AA7E8 | FYI |

Rules
- Status colors are always paired with an icon and a word. Never color alone.
- Dark theme is the showpiece (revised 2026-11-14): the hero adds a status-coloured wash in its top-left corner and
  a soft glow beneath it, and failing Pulse ticks glow. Both are driven by `--wash-strength` and `--glow-strength`
  (0% in light, so light stays flat). The glow always has an offset and a large blur; no zero-offset halos.
- Tints for backgrounds: 8% of the status color over `--surface`. The hero uses `--field-*` (about 9% of the status
  color over `--sheet`) with a matching `--edge-*` border. No gradient washes; the one gradient allowed is the dot
  grid of the App map canvas, because a map is drawn on a dotted ground.
- Dark theme follows `prefers-color-scheme`; a manual toggle sets `data-theme` on `<html>` and is remembered
  (wrap `localStorage` access in try/catch; the UI must work without it).
- Charts: ink for the main series, `--accent` for emphasis, status colors only for status. At most 3 hues per chart.

## 3. Typography

- Families (revised 2026-11-14, replacing Atkinson Hyperlegible): **Bricolage Grotesque** (`--font-display`) for the
  verdict, vital values, brand and every h1 to h3; **Hanken Grotesk** (`--font-text`) for everything else;
  **Geist Mono** (`--font-mono`) for code and ids only. All three are variable fonts self-hosted through
  `@fontsource-variable/*` (no third-party font CDN; the UI works offline and on local networks).
  Atkinson was dropped because its slashed zero looked quirky at display sizes and it gave the product no voice.
- Numbers use tabular figures (`font-variant-numeric: tabular-nums`).
- Scale (px / line-height): 13/18 small, 15/22 body, 17/26 lead, 22/30 section title,
  28/34 screen title (a question), 68/72 verdict (40/44 on mobile), 44/48 vital value (36/40 on mobile). Weights: 400, 500, 600 only.
- Letter-spacing: -0.01em at 28 px and above, otherwise 0; the verdict (68 px) and the vitals (44 px) use
  `--tracking-display` (-0.035em). Headings use `text-wrap: balance`.
- Prose max width 68 characters. Left aligned everywhere. Sentence case everywhere.

## 4. Space, shape, layout

- Space scale (px): 4, 8, 12, 16, 24, 32, 48, 72. Nothing else.
- Radius: 8 controls, 14 panels, 16 the sheet, 20 the hero, 999 pills and Pulse ticks. Not one radius for everything.
- Shell (tinted frame, white sheet): the rail sits on `--frame`; the screens sit on `--sheet`, inset 8 px from the
  window edge with a 16 px radius and a 1 px `--line` border. On phones the sheet is full bleed.
- Elevation, declared once: tone steps (`--frame` < `--sheet` < `--surface`) plus 1 px `--line` borders. Two
  shadows exist: `--shadow-popover` for things that float, `--shadow-lift` for the raised active state of a
  control or nav item and for a hovered map step. Nothing else carries a shadow.
- Layout: left rail 232 px; content column max 1120 px, centred on the sheet, 40 px gutters (16 px on mobile).
- Breakpoints: 640 and 1100. Vitals: 4 columns at 1100 and up, 2 at 640 and up, 1 below.
  Below 640 the rail becomes a bottom tab bar with 4 items plus "More".
- Vitals are ONE raised container (`--surface`, 14 px radius) split by hairlines into equal columns, NOT four cards.

## 5. Components (build once, reuse)

AppSwitcher, RangeSwitcher (segmented), Verdict, Pulse, Vital, Sparkline, InsightItem, EvidenceChip,
RequestRow, StoryTimeline, BarList (ranked bars), VersionCompare, Disclosure ("Details"),
EmptyState, ErrorState, Skeleton, CodeSnippet (with Copy button), Toast, StatusBadge (icon + word).

Every component ships with: all its states in the component tests, keyboard behavior, and a fixture-driven story/screenshot.

## 6. Interaction and motion

- Focus: 2 px `--accent` ring with 2 px offset on every interactive element. Never remove outlines.
- Hover: 4% ink tint. Press: 8%. Disabled: 40% opacity and `aria-disabled`, with a reason in a tooltip or text.
- Motion only when it answers an action, reveals a screen, or shows that data is live. Tokens: `--ease-out`
  (exponential ease-out), `--motion-ui` 180 ms for hover/press, `--motion-reveal` 560 ms, `--stagger` 60 ms.
  - One authored entrance: the top-level blocks of a screen rise 12 px and fade in, one stagger apart
    (`main > *`, and `[data-stagger]` for Overview's own blocks). Nothing else enters.
  - The Pulse sweeps in from the oldest minute; the newest tick then breathes slowly (opacity only). Pointing at a
    minute names it ("18:08: 14 requests, 2 failed") and quietens the other ticks.
  - Vital values count up once, the first time they appear (`CountUp`). The true text is always what React
    renders, so refetches, screen readers and tests never see an intermediate number; reduced motion skips it.
  - The nav has one pill that glides to the current item (`--motion-slide`), instead of per-item backgrounds.
  - Press: buttons scale to 0.97. Hover: rows tint, map steps lift. Skeletons breathe (opacity only).
  - Only `transform` and `opacity` animate. No parallax, no scroll-jacking, no decorative loops.
  - `prefers-reduced-motion: reduce` zeroes every duration, and the two infinite loops (newest tick, skeleton) are
    switched off explicitly.
- Loading uses skeletons matching the final layout (no layout shift). Data refreshes in place; never blank the screen on refetch.

## 7. Charts

- Direct labels instead of legends where possible. Light horizontal grid only. No chart junk.
- Bars start at zero. Lines may start elsewhere but the axis must say so.
- Mark meaningful events on time axes: "Prompt v4 started" as a labelled vertical line.
- Always show the comparison: a faint "usual range" band when a baseline exists.
- Tooltips duplicate nothing the labels already say; every chart has a text summary for screen readers.
- Hit targets at least 24 px; touch targets 44 px.

## 8. Icons

Lucide icons only, 16 or 20 px, stroke 1.75. Icons always accompany text, except icon-only buttons which need `aria-label`.
Status icons: check-circle (good), alert-triangle (warn), x-octagon (bad), info (info).

## 9. Accessibility floor (CI-enforced where possible)

- WCAG 2.2 AA. `@axe-core/playwright` reports zero serious or critical violations on every screen, both themes.
- Full keyboard operation; logical focus order; skip-to-content link; focus is managed on route change.
- Text zoom 200% and 320 px width without horizontal scroll or loss of content.
- Landmarks, headings in order, tables only for real tabular data, live regions for new insights and setup detection.

## 10. Generic tells to avoid (reviewers reject these)

Entrance animation on every element instead of one authored reveal; shadows on things at rest;
all-caps or tracked-out eyebrow labels; small monospace data labels everywhere; middle-dot joined meta strings;
labels shaped "WORD - fragment"; an arrow glyph appended to button or link text; identical rounded cards in a grid;
the same soft grey shadow under everything; gradient washes; glassmorphism; emoji as icons;
highlighting a single word of a headline in color or italics; numbered 01/02/03 markers on content that is not a sequence;
a big-number-with-gradient hero.
