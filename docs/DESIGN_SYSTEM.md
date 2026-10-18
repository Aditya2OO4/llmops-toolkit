# Design system

Implemented in `ui/src/styles/tokens.css` and nowhere else: components use
tokens only, never raw hex or pixel values. Contrast ratios below were
computed and pass WCAG AA (4.5:1 for text) in both themes.

## 1. Concept

**A calm instrument, not a cockpit.** Quiet neutral surfaces, generous space,
one confident sentence per screen, one signature element (the Pulse, see
`docs/PRODUCT_UX.md` Section 4). Boldness is spent in exactly one place: the
verdict sentence and the Pulse. Everything else is disciplined and plain.

## 2. Color tokens

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | #F6F7F4 | #101213 | page background |
| `--surface` | #FFFFFF | #181B1C | panels, popovers |
| `--ink` | #16181A | #ECEFEA | primary text |
| `--muted` | #5A6168 | #9AA29F | secondary text, comparisons |
| `--line` | #DCE0DA | #2A2F30 | dividers, borders |
| `--accent` | #0B6B5D | #4FC3AE | links, primary button, focus ring |
| `--good` | #1A7548 | #52C48A | healthy / better |
| `--warn` | #8F5B00 | #E3B04B | slow / worth a look |
| `--bad` | #B02A2A | #F0746B | failing / needs action / worse |
| `--info` | #2A5AA0 | #7AA7E8 | FYI |

Rules
- Status colors are always paired with an icon and a word. Never color alone.
- Tints for backgrounds: 8% of the status color over `--surface`. No gradients.
- Dark theme follows `prefers-color-scheme`; a manual toggle sets `data-theme` on `<html>` and is remembered
  (wrap `localStorage` access in try/catch; the UI must work without it).
- Charts: ink for the main series, `--accent` for emphasis, status colors only for status. At most 3 hues per chart.

## 3. Typography

- Family: **Atkinson Hyperlegible Next** for text and numbers (designed for legibility; it supports the
  "newcomer-friendly" promise), **Atkinson Hyperlegible Mono** for code and ids only.
  Self-host through `@fontsource/*` packages (no third-party font CDN; the UI must work offline and on local networks).
  Verify the packages exist with `npm view`; if not, fall back to `@fontsource/atkinson-hyperlegible` and
  `ui-monospace`, and log it in `DECISIONS.md`.
- Numbers use tabular figures (`font-variant-numeric: tabular-nums`).
- Scale (px / line-height): 13/18 small, 15/22 body, 17/26 lead, 22/30 section title,
  28/34 screen title (a question), 44/48 verdict (28/34 on mobile). Weights: 400, 500, 600 only.
- Letter-spacing: -0.01em at 28 px and above, otherwise 0.
- Prose max width 68 characters. Left aligned everywhere. Sentence case everywhere.

## 4. Space, shape, layout

- Space scale (px): 4, 8, 12, 16, 24, 32, 48, 72. Nothing else.
- Radius: 8 controls, 14 panels, 2 Pulse ticks, 999 pills. Not one radius for everything.
- Elevation: none by default (1 px `--line` borders). One shadow, popovers only: `0 8px 24px rgb(0 0 0 / .12)`.
- Layout: left rail 232 px; content column max 960 px, left aligned, 40 px gutters (16 px on mobile).
- Breakpoints: 640 and 1100. Vitals: 4 columns at 1100 and up, 2 at 640 and up, 1 below.
  Below 640 the rail becomes a bottom tab bar with 4 items plus "More".
- Vitals are open blocks separated by whitespace and a hairline, NOT boxed cards.

## 5. Components (build once, reuse)

AppSwitcher, RangeSwitcher (segmented), Verdict, Pulse, Vital, Sparkline, InsightItem, EvidenceChip,
RequestRow, StoryTimeline, BarList (ranked bars), VersionCompare, Disclosure ("Details"),
EmptyState, ErrorState, Skeleton, CodeSnippet (with Copy button), Toast, StatusBadge (icon + word).

Every component ships with: all its states in the component tests, keyboard behavior, and a fixture-driven story/screenshot.

## 6. Interaction and motion

- Focus: 2 px `--accent` ring with 2 px offset on every interactive element. Never remove outlines.
- Hover: 4% ink tint. Press: 8%. Disabled: 40% opacity and `aria-disabled`, with a reason in a tooltip or text.
- Motion only when it answers an action or draws attention to live data: 120 ms ease-out for expand/collapse and toggles;
  the Pulse's newest tick animates once (200 ms). No entrance animations, no hover lifts, no parallax.
  `prefers-reduced-motion: reduce` turns all of it off.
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

All-caps or tracked-out eyebrow labels; small monospace data labels everywhere; middle-dot joined meta strings;
labels shaped "WORD - fragment"; an arrow glyph appended to button or link text; identical rounded cards in a grid;
the same soft grey shadow under everything; gradient washes; glassmorphism; emoji as icons;
highlighting a single word of a headline in color or italics; numbered 01/02/03 markers on content that is not a sequence;
a big-number-with-gradient hero.
