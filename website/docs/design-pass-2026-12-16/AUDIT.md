# Design pass audit, 16 Dec 2026

Combined findings from Impeccable (critique, audit, the `detect` engine on 5 pages at 1440x900 and 390x844),
Taste (copy-lint on the rendered pages, a quick `consistency.mjs` run on the home page) and Emil Kowalski's skills
(review-animations, fix-layout-shift with a Slow 4G, cold-cache Playwright harness). Baseline screenshots, console
logs and the layout-shift report are in `website/screenshots/before/`.

The direction is fixed: ivory mahjong, jade felt band, tile tray, red only on prices, Buy and the turned-over word
(see `DESIGN.md`). Findings that would change that look are listed at the bottom with why they were dropped.

Scores before the pass: Impeccable audit 14/20 (A11y 3, Performance 3, Theming 3, Responsive 3, Integrity 2).

## High

| # | Where | Problem | Fix | Skill |
|---|---|---|---|---|
| H1 | `app/main.py` (any 404, 409, 400, 503) | A missing page or a failed checkout shows raw JSON (`{"detail":"Not Found"}`) on a white page: the site disappears. | An HTML error page in the felt-band layout for browser requests; webhooks and the admin 401 keep their API responses. | Impeccable harden (API errors), critique (error recovery) |
| H2 | `static/fonts/fonts.css` via `@import` in `style.css`; every page | Load-time layout shift from web fonts swapping in. Vietnamese deck page CLS 0.23 at 390 and 0.20 at 1440 (Slow 4G, cold); Cantonese 0.085; resend 0.066. The `@import` also chains a third request before any font starts. | Link `fonts.css` from `<head>`, preload the two Latin files, and add metric-matched fallback faces (`size-adjust`, ascent/descent overrides computed from the font files) so the swap no longer moves text. | Emil fix-layout-shift (fonts), Impeccable optimize (fonts) |
| H3 | `templates/success.html` | The thank-you page, the peak of the purchase, is the only page without the felt band; its heading sits on ivory like a form. | Give it the same felt title band as every other page, keep the download button as the one red action. | Impeccable critique (peak-end rule, consistency) |
| H4 | `templates/index.html` `.point h2` vs `static/style.css` `.point h3` | The three points' headings are `h2` but styled as `h3`, so they fall back to the browser's 1.5em and break the heading scale (an h2 smaller than the h3 deck names below it). | Style `.point h2` at `--text-title`, ink colour as Ethan approved. | Taste checker (heading-scale), Impeccable typeset |

## Medium

| # | Where | Problem | Fix | Skill |
|---|---|---|---|---|
| M1 | `_sample_card.html`, `.sample-card .answer` | The answer line is reserved with `visibility: hidden` under the translation, leaving a 60px hole between the sentence and the hint before you flip. | Stack the hint and the answer in one grid cell: the hint shows before the flip, the answer replaces it after. Same height, no shift, no hole. | Emil fix-layout-shift (reserve space), Impeccable layout (grouping) |
| M2 | `product.html` `.mini-card .answer` | Revealing a card switches the answer from `display:none` to `block`, so the card grows and pushes the cards below it. | Same stacked slot: a "Tap to see the answer" cue is replaced by the answer. | Emil fix-layout-shift (after interaction) |
| M3 | `.site-header` | The hairline under the nav runs past the content edges by the gutter on each side. | Draw the line at the content width. | Taste checker (container-edges) |
| M4 | `base.html` | No skip link; keyboard users tab through the nav on every page. | Add "Skip to content", visible on focus. | Taste checker (skip-link), Impeccable audit |
| M5 | `.site-header nav a` on phones | Nav links are 36px tall (8px padding), under the 44px touch target. | 44px minimum block size on phones. | Impeccable adapt / audit (touch targets) |
| M6 | `style.css` reduced-motion block | One global `0.01ms` kill. The tile flip then snaps but the face swap still waits 210ms, so the tile shows blank for a moment; feedback is lost rather than softened. | Intentional reduced path: the tile crossfades face down to face up, no rotation, no lift, no dust. | Impeccable audit (motion sensitivity), Emil (reduced motion means gentler, not none) |
| M7 | `.btn`, `.btn-ghost` `:active` | Press feedback is a 1px drop. | `scale(0.97)` on `:active`, 160ms strong ease-out. | Emil design-eng (buttons) |
| M8 | Hover styles (`.sample-card:hover .back`, `.mini-card:hover`, buttons) | Hover isn't gated, so on phones a tapped tile/card keeps its hover look. | Wrap hover styles in `@media (hover: hover) and (pointer: fine)`. | Emil design-eng (touch hover) |
| M9 | `.points` | The points sit 40px under the felt but 120px above Decks; the first section is crowded against the band. | 64px above the points (`--space-2xl`). | Impeccable layout (rhythm) |

## Low

| # | Where | Problem | Fix | Skill |
|---|---|---|---|---|
| L1 | `.blank`, answers | The red word snaps in. | 160ms colour/opacity crossfade on reveal. | Emil improve-animations |
| L2 | Nav links, deck titles, footer links | Underline pops in on hover. | Underline colour fades in (150ms), no layout change. | Taste motion (underlines draw), Emil |
| L3 | Hero tray on the home page | Nothing tells the eye where to land on first load. | The tiles are dealt into the tray once on load: a short staggered drop (40ms apart, 260ms each). Off under reduced motion. | Taste motion (hero enters once), Emil find-animation-opportunities |
| L4 | `ul.plain` on deck pages | Stragglers ("translation" alone on its line). | `text-wrap: pretty` on list items. | Impeccable detect (straggler) |
| L5 | `.tray .sent .blank` | Blank underline sits flush on the text. | 2px bottom padding. | Impeccable detect (cramped-padding) |
| L6 | `<meta name="theme-color">` | `#0b3a2c` doesn't match the felt (`oklch(31% 0.065 168)` = `#003a2c`-ish), so the phone status bar shows a different green. | Use the felt colour. | Impeccable polish (browser surfaces) |
| L7 | "Preview" buttons on the deck list | Label has no object. | "Preview deck". | Taste checker (copy-buttons) |

## Dropped (conflict with the set direction)

| Finding | Source | Why dropped |
|---|---|---|
| Cream / beige page background | Impeccable detect `cream-palette` | Ethan asked for an ivory ground: it is the tile face. |
| Hard offset shadows on tiles | Impeccable detect `hard-offset-shadow` (advisory) | The 5px and 9px offsets are the tile's bone layer and green back: they draw a real mahjong tile's thickness. |
| One section per screen, hero alone on the first screen, section heights | Taste `section-height`, `one-section`, `hero-screen` | The home page is a short catalogue, not a landing page; Ethan approved this layout. |
| More photographs, product shown big, "no-visual" on Decks | Taste house rule 6, `product-shown`, `no-visual` | The imagery is the product itself (real cards); there are no photographs in this direction. |
| h1 should name the category and buyer | Taste `copy-headline` | Ethan picked the head "Learn each word in a sentence." |
| Licence lines in the footer are a "credit wall" | Taste `credit-wall` | The CC BY-SA and Stripe lines are required notices. |
| Answer hidden from the page with scripts off | Taste `hidden-content` | The missing word is the puzzle; it is in the DOM and read out once revealed. |
| Swap palette, fonts or radius from a deal | Taste `start.mjs deal` | Palette and fonts are fixed by the direction. |
| Strong Emil curves replace all easing | Emil standards | Kept the existing `--ease-out` (0.16, 1, 0.3, 1), which is already a strong ease-out; added Emil's curve only for press feedback, see DECISIONS.md. |
