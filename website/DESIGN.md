# Cloze Enough storefront: design system

The site as it stands after the 16 Dec 2026 design pass. The direction is Ethan's pick from 15 Dec 2026 (the
ivory mahjong mix of previews G1 and G3) and does not change here. The source of truth for every value is the
`:root` block at the top of `static/style.css`, under the Hallmark stamp; this file explains it. Why things
changed is in `DECISIONS.md`, what changed by file in `CHANGELOG.md`.

## The idea

The top of every page is a mahjong table: a jade felt band holding the nav and the page's first screen. On it sits
an ivory tile tray with a real sentence from the deck. In Chinese (and the home page's daily Japanese and Korean
sentences) each character is a tile and the missing word lies face down, green side up; tapping turns it over.
Below the felt is ivory paper, the colour of a tile face, where everything is plain text.

## Colour

All colours are OKLCH tokens. Hex values are approximate, for reference.

| Role | Token | Value | Used for |
|---|---|---|---|
| Paper | `--color-paper` | oklch(96.5% 0.02 92), about #f8f3e5 | Page ground below the felt |
| Paper 2 / 3 | `--color-paper-2`, `-3` | 93%, 89.5% | Quiet hover fills, slots |
| Field | `--color-field` | oklch(99% 0.008 92) | Mini cards, inputs |
| Ink | `--color-ink`, `-ink-2`, `--color-muted` | 22%, 32%, 45% L, hue 160-168 | Text, secondary text, metadata |
| Rule | `--color-rule` | oklch(84% 0.03 120) | Hairlines on paper |
| Felt | `--color-felt`, `-deep`, `-line` | oklch(31% 0.065 168), about #003a2a | The band, its hover fill, its hairline |
| Felt text | `--color-felt-ink`, `-ink-2`, `-reading` | 95%, 86%, 82% L | Text on the felt, readings |
| Tile inks | `--color-green`, `--color-blue` | 42% L | Headings on paper, links, sample words |
| Red | `--color-accent`, `-text`, `-hover` | oklch(52% 0.2 27), about #c2181d | **Only** prices, Buy and the turned-over word |
| Tiles | `--color-tile`, `-edge`, `-back`, `-shadow`, `--color-tray` | | Tile face, bone layer, green back, tray |
| Focus | `--color-focus` (blue) on paper, `--color-focus-felt` (ivory) on the felt | | 2-3px outlines |

`theme-color` is `#003a2a`, the felt. There is no dark mode: the felt is the site's dark surface.

## Type

| Role | Family | Size token | Notes |
|---|---|---|---|
| Display and headings | Alegreya 600/700 | `--text-display` (hero), `--text-display-s` (page heads), `--text-section`, `--text-title`, `--text-2xl` | `font-synthesis: none`, `text-wrap: balance` |
| Body and UI | Hanken Grotesk 400/600/700 | `--text-md` (1rem body), `--text-lead`, `--text-lg`, `--text-sm`, `--text-xs` | `text-wrap: pretty`, 65ch measure |
| Chinese | Noto Serif HK 700 | | Split by Unicode range; only used slices download |
| Daily Japanese and Korean tiles | "Noto Serif Daily" (Noto Serif JP and KR cut to the 21 daily sentences) | | Regenerate with `scripts/make_daily.py` |

Heading levels: `h1` hero or page head; `h2` section heads (`.section-title`, `--text-section`, green) and the three
home points (`--text-title`, ink); `h3` deck names in the list (`--text-2xl`, green).

**Loading.** `templates/base.html` preloads the Latin files of Alegreya and Hanken Grotesk and links
`static/fonts/fonts.css` directly. `fonts.css` starts with "Alegreya Fallback" and "Hanken Grotesk Fallback":
Times New Roman and Arial (or Liberation Serif and Sans) scaled with `size-adjust` and ascent/descent overrides
to the web fonts' metrics, so nothing moves when the fonts swap in. If a font file changes, recompute them with
`docs/design-pass-2026-12-16/metrics.py`.

## Space and layout

- Spacing scale (4px base): `--space-3xs` 2, `2xs` 4, `xs` 8, `sm` 12, `md` 16, `lg` 24, `xl` 40, `2xl` 64,
  `3xl` 96, `4xl` 144.
- Container 1200px with `--gutter` 64px (24px under 60rem, 16px under 40rem). Every block sits on the `.wrap`
  edges, including the header hairline, which is drawn at content width.
- Section gaps: `--section-gap-s` 120px (80, 56 on smaller screens) between the big sections; 64px from the felt
  to the first section on paper.
- Breakpoints: 60rem (hero and grids go to one column, deck rows stack), 40rem (phone header, tile size from the
  screen width so eight tiles always fit one row).
- Touch targets: buttons 48px (52px large); phone nav links 44px.
- Nav, signed in: "Your decks" then "Signed in as <email>" (`.signed-in`, plain text, email cut at 22ch, 18ch on phones).
- Radii: `--radius-card` 10px, `--radius-tile` 8px, `--radius-tray` 14px, `--radius-pill`.

## Components

- **Felt band** (`.felt`): nav (`.site-header`) plus the page's first screen: the home hero, a deck's hero, or a
  `page-head` with the page title. Every page has it, the thank-you and error pages included.
- **Tile tray** (`_sample_card.html`): the one raised object on the felt. Tiles have a hard 5px bone layer and a
  9px green back (their thickness, not a drop shadow). Under the tray: the English sentence, then one shared slot
  (`.reveal-slot`) that holds the hint before the flip and the answer after, so the card never changes height.
- **Felt deck** (deck pages, `.felt-deck` in `product.html`): the first three preview cards (`Product.hero_cards`,
  `HERO_CARDS` in `app/catalog.py`) sit on the felt as three tile trays stacked in one grid cell, so the band keeps
  the tallest card's height. Round 44px outline arrows step through them, looping; on wide screens they sit out in
  the column gap and the gutter so the tray keeps its full width (eight tiles a row), centred on the tray, and the
  script gives every tray the tallest one's height so they never move. On phones (under 40rem) the arrows sit in a
  row above the tray around "Card 1 of 3". The entering card slides 24px in from its side and fades up
  (`--dur-short`, after `--dur-micro`); its tiles are dealt again (`deal-again`). Arrow keys and a swipe also step.
  No JS: all three cards listed, no arrows. Reduced motion: crossfade in place, no deal. "More cards" lists the
  rest (cards 4 on).
- **Anki pictures** (deck pages, `.anki-shots`): "In the Anki app", after "What's on each card". Three real
  screenshots of the deck in Anki's desktop app (`scripts/anki_shots.py`): a Cloze question, its answer, the deck
  list. Tracks follow the pictures' widths (920, 920, 1240) so they stand equally tall; hairline, `--radius-card`, no
  window frame or shadow; a caption under each; each links to its full-size file. One column under 60rem.
- **Mini cards** (deck pages): ivory field cards in a two-column grid. Same `.reveal-slot`: a "Show the answer"
  cue, replaced by the answer.
- **Deck rows** (home): name and tagline, then the deck's own words for the same five meanings, from four sets
  (`SAMPLE_MEANINGS` in `app/catalog.py`: eat/water/friend/tomorrow/good, buy/money/today/work/car,
  read/book/house/sleep/night, go/see/rain/father/hot; each deck's `sample_words` in `catalog.json` has one list
  per set). All sets sit stacked in the same cells, so the columns never change width; only one set shows, as text
  in the deck's script, then price or "Coming soon" and one button ("View deck" or "Preview deck"). The rows share
  one column grid (`subgrid` on `.reel`), so a legend over the words column lines up with every deck. On phones
  the legend goes and each word carries its meaning underneath.
- **Deck search** (home, `[data-deck-search]`, `static/deck-search.js`): a labelled field, "Find a language", between the
  Decks heading and the reel; "Search" in the nav goes to it and puts the cursor in it. Typing filters the rows below
  at once and shows "2 of 19 decks" beside the field. It reads each row's `data-search` (`Product.search_text`: language,
  product and the catalog's optional `search_terms`), ignores accents and words like "learn" or "deck", and forgives one
  typing slip. While searching, the reel stops and its controls hide; clearing the field (or Escape) brings it back as
  it was. No match: one line with an email link and "Show every deck". The search is kept in the address (`/?q=korean`).
  No motion, no red. Without JS the field is hidden, since every deck is listed.
- **Deck reel** (home, `[data-reel]`): when there are more decks than fit (4 on desktop, 3 under 60rem) the rows
  sit in a window that steps up one deck at a time and loops, with the edges faded by a mask. All rows are made
  the height of the tallest, so each step is one row. "Show all N decks" lists them in full (and stops the motion);
  "Scroll through the decks" brings the reel back. Two round arrow buttons (48px, ink outline, green arrow) sit
  at the right of that row and point the way you'd scroll: down shows the next deck, up the previous one; they only show while the reel runs. Without JS or with reduced motion, every deck is listed.
- **Buttons**: `.btn` is red and only for buying or downloading; `.btn-quiet` (ink outline) on paper; `.btn-ghost`
  (ivory outline) on the felt. Buy and resend buttons show a busy label and can't be pressed twice.
- **Error page** (`templates/error.html`): felt page head, one sentence, "See the decks", a support line. Used for
  browser requests that end in 404, 400, 409 or 503.
- **Revision page deck list** (`/study`, `.deck-rail`): with two or more decks, a ruled list on the felt left of
  the tray (17rem), one line per deck: the language in Alegreya and today's "3 due, 20 new", "Done for today" or
  "Not online yet". The open deck has a felt-deep fill and a 3px ivory bar on its left edge (no red). Clicking a
  deck swaps the card in place and the URL follows (`/study/<deck>`, back button works). Under 60rem the list
  folds under a full-width "Switch deck" outline button above the deck name; without JS it is always open. A
  deck's first open shows "Getting your deck, 4.1 of 18.9 MB. Only the first time." over a 4px ivory progress
  bar (`.study-progress`, scaleX). "That's everything for today" offers the next deck with cards waiting.
  The list holds every deck, open to everyone (signed out too): owned decks first, then the rest locked under a
  sentence-case group line, each locked row greyed (felt second ink, regular weight) with a small lock and "Locked".
- **Locked deck** (`/study/<deck>` for a deck the user doesn't own): the same felt and title with a lock before it.
  No lock covers the tray: the deck's free sample (`previews/<slug>.json`, up to 10) is dealt straight away as
  Cloze cards on the normal tray, with the same buttons, flip, cradle and deck-switch shuffle; nothing is saved.
  An ivory outline tag, "Free sample: card 3 of 10", stands where the counts go. After the last card the card
  stays and a felt veil (`.sample-end`, felt at 93% with a 3px blur) covers the tray: "Enjoyed this deck?", one
  line, a red Buy button with the price that opens the deck page (or a ghost "See the deck" before it is on sale)
  and a ghost "Sample again", whose first new card knocks the old one out. Signed out, a small "Sign in if you
  bought it" link sits under them. The tray only grows downwards if the veil needs more room. If the sample
  fails, the greyed tray with a lock and a retry button shows. No JS: a line with the deck and sign-in links.
- **Tray position**: every state of the study stage (loading, downloading, a card, not online yet, done for
  today, failed, end of sample) puts its tray first, at the top of the stage at full width and at least 200px
  tall, so the tray never moves between states, decks or samples.
- **Study screen** (`/study/<deck>`, `templates/study.html`, `static/study.js`): on the felt, the deck name and
  today's New, Learning and Review counts, one tray with the card (tiles for Chinese, the missing word face down on
  Cloze cards), then one row that holds either "Show answer" or the four answer buttons (`.rate`, ivory outlines,
  each with its FSRS interval and its key, 1 to 4), then the answer (`.study-answer`, fades up 6px). Recordings never
  play by themselves: the answer has "Play the word" and "Play the sentence" pills (keys W and S), and a Volume
  range (`.study-volume`, ivory accent, kept per device) sits beside the counts. Keys: Space, 1 to 4, W, S; the
  key labels hide under 40rem.
  Settings and help sit on the paper below.
- **Your decks** (`/account`): ruled rows (`.library-row`) with the deck name and two quiet buttons; account
  actions in a three-column grid (`.account-grid`).
- **Public view bar** (owners only): ink strip, sticky at the top of every page while an owner sees the site as a
  visitor or a buyer; pill buttons for the two views (current one filled) and an Exit link. Started from the Public
  view block on Your decks; the `ce_view` cookie lasts a day.
- **Sources table** (`_credits.html`, `.credits`; data in `credits/<slug>.json`): the last section of a deck page
  (`#credits`) and of the study page, where it follows the open deck. Three columns, part of the deck, where it
  comes from, licence, on hairlines with no fill, links in the usual blue. "Who recorded them" opens the list of
  people in place (native `details`, two columns). Under 40rem each row stacks: part, source, then licence in muted small text.
- **Skip link**: first tab stop, ivory pill on the felt.

- **Customer lookup** (`/owner/customers`, owners only): a search row (44px field and quiet button), then each
  account as a ruled block (display-face name, a fact grid of muted labels over values), problems as list items
  on a 3px ink rule, notes on a green rule; orders in the `/admin` table with a sub-row for issues and the
  "File order N in" account picker. No red.

## Motion

Tokens: `--ease-out` cubic-bezier(0.16, 1, 0.3, 1), `--ease-in-out` cubic-bezier(0.65, 0, 0.35, 1);
`--dur-micro` 120ms, `--dur-press` 160ms, `--dur-reveal` 200ms, `--dur-deal` 260ms, `--deal-step` 40ms,
`--dur-flip` 420ms, `--land` 330ms, `--dur-dust` 520ms, `--dur-call` 1100ms, `--dur-knock` 420ms, `--dur-swing` 560ms,
`--ease-swing` cubic-bezier(0.3, 0.8, 0.4, 1).

| Moment | What moves | Timing |
|---|---|---|
| The deal (on load, once) | Tray tiles drop 12px and fade in, left to right | 260ms ease-out, 40ms apart |
| The flip (the signature) | On every card, in every script (CJK: one tile per character; other scripts: one word-wide tile; the "More cards" list too). Face-down tiles lift, turn over in 3D and land together, the same for every language and word length; dust; 碰 stamp at a random clear spot in the tray with a random tilt (seen, never spoken); one clack, the same sound every time | 420ms ease-in-out; landing at 330ms |
| The answer | Hint fades out, answer fades in as the tile lands (other cards: right after the hint goes) | 120ms out, 200ms in |
| The cradle (study page) | After an answer the tray stays put. The new card's tiles slide in from the tray's right edge (the tray clips them, so they appear as they reach it) as a loose row whose gaps close as it slows. When the first new tile meets the last old one, the old tiles are knocked out to the left all at once, like a Newton's cradle: the same distance each, the far end a little faster so the row spreads apart, each with its own skid (up to 9px) and spin (4° to 18°). Tiles slide and collide, they never turn over; a turned-over word stays face up and a face-down tile stays face down. The new row rebounds a few px past its place and settles; its tiles aren't dealt | approach up to 240ms (ease-in), knock 420ms (+10ms per tile), settle 560ms, `--ease-swing` |
| Hover (mouse only) | Face-down tile rises 3px; buttons fill; link underlines fade in | 120-160ms |
| Press | Buttons scale to 0.97 | 160ms ease-out |
| The deck reel (home) | The deck list steps up one row, holds, loops; pauses on hover, focus, a touch (8s) or a hidden tab; a deck reached by Tab is brought into view | 900ms ease-in-out (`--dur-reel`), 2.56s hold (`--reel-hold`) |
| The tug (home) | The up and down arrows under the reel pull the list one deck on a spring: it shoots about 30% past the slot, bounces once or twice and settles; rows further from the middle trail by up to 16px, so the list stretches and bunches like cars on a rope. Presses add up (two quick presses pull two decks). Auto-stepping waits 4s after a tug | spring stiffness 420, damping 15, kick 900px/s, about 0.8s to settle; arrow nudges 2px on hover, 3px and the button scales to 0.92 on press |
| End of a sample (/study, decks not owned) | The felt veil fades over the tray and its lines fade up 6px | `--dur-reveal`, `--ease-out`; reduced motion: fades only |
| The shuffle (switching decks on /study) | The tray stays put. Its tiles (every word, any script) come loose where they lie, and tiles from other languages are slid in flat from both sides at a hand's pace (about a third face down). Two unseen palms, a tile and a half across, travel round the pile's edge in the same direction, half a turn apart, scrubbing in quick small circles as they go (like the reference wash video Ethan shared, 21 Dec) and pressing the outer tiles along and slightly inward; tiles under a palm move with it and stop quickly once it moves on; they start round the tiles as they lie, draw in to a packed pile, and reach round any stray. The pile turns as a whole; tiles nearer the middle move only when their neighbours knock into them. Tiles are heavy boxes (`Wash` in `study.js`): contacts are solved on positions so they never pass through each other or the rim, a knocked tile carries on and slows on the felt, turning never faster than 0.9 rad/s and three times harder to turn than a plain box (a palm drags a tile mostly square), never turning over. The new card's own tiles are slid into the wash with the rest as soon as the card is ready. When the wash ends the palms lift, the new card's tiles are picked up and set down in their places (lifted slightly, so they pass over the rest), and both hands draw the rest of the pile off the nearer side, fading past the rim; then the rest of the card fades in. Runs over the stage (`.pile`, aria-hidden) while the deck loads underneath; answering waits for it. Reduced motion: none, the card changes in place. Tune it in the standalone playground first | washing 1.6s at least, 3s at most; palms travel 600px/s, scrub circle 0.7s; settling about 0.5s |
| Word sets (home) | Every third step, during the hold, the words and legend change to the next set: old words rise and fade out, new ones rise in, column by column | 360ms ease-out (`--dur-swap`), 60ms per column (`--swap-step`) |

Rules: transform and opacity only; hover never moves the hovered element itself (a child moves); every hover
style sits inside `@media (hover: hover) and (pointer: fine)`. **Reduced motion** keeps every state change but
no movement: the deck reel never starts (every deck is listed, first word set only), the tile crossfades face down to face up in place, the study cradle crossfades the next card in place, the 碰 stamp fades, nothing is dealt, buttons don't
shrink, smooth scrolling is off. Sound plays only when a tile turns face up.

## Checking

`docs/design-pass-2026-12-16/` holds the scripts used in the pass: `shoot.py` (full-page screenshots at 390 and
1440 plus console errors and overflow), `shifts.py` (layout shift on Slow 4G with a cold cache, before and after
revealing cards) and `metrics.py` (fallback font metrics). Run them against `uvicorn app.main:app` on port 8000.
