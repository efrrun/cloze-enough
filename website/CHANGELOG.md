# Changelog (design)

## 2026-12-22, deck search on the home page

- `templates/index.html`, `static/style.css`, `static/deck-search.js` (new): "Find a language" above the deck list filters it.
- `templates/base.html`: "Search" in the nav. `app/catalog.py`, `catalog.json`: optional `search_terms` per deck.

## 2026-12-22, the decks in the Anki app

- `templates/product.html`, `static/style.css`: "In the Anki app" section (`.anki-shots`, `.shots`) on every deck page.
- `static/shots/`: three pictures per deck, taken by the new `scripts/anki_shots.py`; listed in `catalog.json`.

## 2026-12-22, sources and credits on deck and study pages

- `templates/_credits.html` (new), `product.html`, `study.html`: a "Sources and credits" table for each deck: word choice,
  meanings, readings, sentences, audio (with everyone who recorded it) and each source's licence.
- `static/study.js` (`showCredits`): the table follows the deck when you switch, from `/decks/<slug>/credits`.
- `scripts/make_credits.py` (new) writes `credits/<slug>.json` from the build's `CREDITS_AND_LICENCE.txt`.

## 2026-12-21, the wash, after a real wash video

- `static/study.js` (`Wash.P`): palms scrub in small quick circles (`stroke` 0.7s, `loop` 0.5 palm radii) while they
  travel round the pile at 600px/s; palms are a tile and a half across; they grip harder (22/s, up to 6000px/s²,
  `firm` 0.6) and tiles stop quickly once let go (felt 900px/s²); turning capped at 1.2 rad/s. Other-language
  tiles start closer and arrive sooner. Playground (project files) updated to match.

## 2026-12-21, the new card's tiles are washed too

- `static/study.js`: once the new deck's card is ready, `deal()` slides its tiles into the wash with the rest. At the
  end (`settle()`) they are set down in their places (`Wash.P.land`, lifted slightly with `lift`, no contacts while
  lifted) while the hands draw the rest off the nearer side (`world.clear`, `Wash.P.clearSpeed`). The edge-of-hand
  sweep and the row that followed it are gone. The outgoing card is never dealt back in.
- Playground (project files `shuffle/wash-playground.html`) updated to match.

## 2026-12-21, the wash, faster and steadier

- `static/study.js` (`Wash.P`): palms travel 560px/s (was 320), grip 12 and up to 2200px/s² (was 8 and 1100), gather
  160px/s, felt 260px/s², draw-in 0.7s; palms start after 0.05s and reach full pace in 0.3s. New `spinWeight` (3)
  makes tiles three times harder to turn; turning capped at 0.9 rad/s (was 1.6); a palm's drag acts near the tile's
  middle, so it slides tiles more than it turns them. Sweep up to 1300px/s. Washing 1.6s to 3s (was 2.2s to 3.4s).
- Playground in project files (`shuffle/wash-playground.html`) updated to the same code, with a spin resistance slider.

## 2026-12-21, the wash: heavy tiles that circle as a pile

- `static/study.js`: the shuffle's physics replaced by `Wash` (`Wash.P` holds every tuning value, `Wash.Body`,
  `Wash.World`). Contacts are solved on positions over 8 substeps, so tiles no longer pass through each other;
  velocities come from real movement, so knocked tiles carry on and slow on the felt (170px/s²). The palms
  drag the tiles under them (force-limited, so tiles feel heavy) and travel round the pile's edge, drawing in to
  a packed pile and reaching round strays, so the pile circulates as a whole. Turning is capped at 1.6 rad/s.
  Washing lasts at least 2.2s (was 1.7s), at most 3.4s.
- The same `Wash` code runs in a standalone playground (project files, `shuffle/wash-playground.html`) with
  sliders for every value in `Wash.P`.
- `DESIGN.md`, `DECISIONS.md`: the shuffle entries updated.

## 2026-12-21, the shuffle washes like hands

- `static/study.js`: the shuffle's physics reworked. The two hands are now round palms that circle just round the
  pile's outline (`outline()`, `palmOn()`, `press()`) and touch only the outer tiles; the pull to the middle is
  gone, so inner tiles move only through knocks. Tile-on-tile contacts use the real contact point with friction
  (`deepest()`, `collide()`), the random spin kick is gone, felt friction slows tiles to a stop, and turning is
  capped at `SPIN_MAX` (2 rad/s). Other languages' tiles are pushed in flat at a hand's pace; the sweep is the
  edge of a hand that pushes the pile off, with the new card's tiles following behind it. Washing lasts at least
  1.7s (was 1.3s).
- `DESIGN.md`, `DECISIONS.md`: the shuffle entries updated.

## 2026-12-21, sampling decks you don't own; the tray never moves

- `templates/study.html`: a deck not owned renders a loading tray (`data-autosample`) and the "Free sample: card
  1 of N" tag; the locked tray, its lock and the "Sample N cards" button went; a no-JS line instead.
- `static/study.js`: `startSample(again)` runs on load and on switching to a deck not owned, caching each deck's
  sample; `sampleDone()` keeps the last card and adds the `.sample-end` veil (Buy or See the deck, Sample again);
  `stateBox()` gives every state a tray first; `showLocked(failed)` is the retry screen.
- `static/style.css`: `.sample-end*`, the sample tag, `.study-state` loses its top padding; reduced-motion line.
- `app/account_routes.py`: decks not owned carry `for_sale` and `price` for the veil.

## 2026-12-17, deck-switch shuffle reworked

- `static/study.js`: `shuffle()` rewritten: the tray stays, tiles come loose and are washed with a small 2D
  physics loop (boxes that collide, spin, never flip; some start face down); `trayTiles()` turns a card's tiles
  and typeset words into bodies; the new card's tiles slide into place. Loading boxes carry `data-state="loading"`.
- `static/style.css`: `.pile*` rules replaced (`.pile-body`, `.pile .words`); stamp line updated.

## 2026-12-17, the cradle keeps the tray; every word on a tile

- `static/study.js`: `tilesFor(text, into, lang)` puts non-CJK text on one tile per word (`.tile-word`), with
  edge punctuation as `.punct`; `faceDown()` makes one word-wide face-down tile for non-CJK; every card uses
  `.tiles`. `cradle()` rewritten: the tray stays, old tiles are copied into `.knocked` over it and knocked out
  left as the new tiles slide in from the tray's right edge. `isTiles()` removed.
- `static/style.css`: `.tile-word`, `.knocked`, `.tray.swinging`; the stage-level cradle rules removed.

## 2026-12-17, the study cradle

- `static/study.js`: `cradle(out, card)`; `rate()` hands the answered card to `render()`, which knocks it out as
  the next card swings in (Web Animations, transform and opacity only); crossfade under reduced motion.
- `static/style.css`: `--dur-knock`, `--dur-swing`, `--ease-swing`; cards share the stage's one cell; the stage
  clips horizontally while a swing runs and has 12px of side room for the tray's shadow and the rebound; swung
  cards' tiles aren't dealt again.

## 2026-12-17, deck-switch shuffle

- `static/study.js`: `shuffle()` runs on every in-page deck switch (Web Animations); answering waits for it.
- `static/style.css`: `.pile`, `.pile-ghost`, `.pile-tile`, `.pile-chosen`, `.pile-name`, `.study-stage.shuffling`;
  reduced-motion line.
- `app/catalog.py`: `LANG_TAGS`, `pile_words()`; `app/main.py`: `pile_words` template global;
  `templates/study.html`: `#study-pile` JSON.
- `tests/test_study.py`: `test_deck_switch_shuffle_has_words_in_every_language`.

## 2026-12-17, study audio on request, volume, shortcut labels

- `static/study.js`: the word and sentence recordings no longer play when the answer shows; "Play the word" (`W`)
  and "Play the sentence" (`S`) buttons carry their key; one volume (`ce_volume` in localStorage) through a Web
  Audio gain where there is one; `R` replaced by `W` and `S`.
- `templates/study.html`: `.study-volume` range beside today's counts; `<kbd>` 1 to 4 on Again, Hard, Good, Easy;
  `aria-keyshortcuts` on the show, answer and play buttons; keys help updated.
- `static/style.css`: `.rate-name`, `.study-volume`, `kbd` in `.rate-btn` and `.play`; keys hidden under 40rem.


## 2026-12-17, purchases kept with Google accounts, customer lookup

- `templates/product.html`: signed out, the buy area is one red "Sign in to buy for $5" button to `/signin`; signed
  in, the usual consent and Buy form, with "kept with <email>" in the fine print.
- `templates/success.html`: "The link doesn't expire and has no download limit"; signed in, the order is filed in
  the account and the page says so; signed out, "Sign in with Google" returns to the same page and files it.
- `templates/download_error.html`, `terms.html`: no expiry or cap wording, no /resend links; points to Your decks.
- `templates/owner_customers.html` (new, `/owner/customers`): search row, ruled account blocks with a fact grid,
  problems on an ink rule and notes on a green rule, the orders table with an "File order N in" picker under each
  order. Reuses the `/admin` table styles.
- `templates/admin.html`: "Account" column instead of "Link expires"; link to Customer lookup.
- `templates/account.html`: owners get a Customer lookup block.
- `templates/base.html`: third public view, "Your own purchases" (short label "Mine").
- `static/style.css`: `.lookup-*` styles.
- Screenshot: project files `redesign-previews/customer-lookup/lookup-pat.png`.
## 2026-12-17, study page open to everyone, locked decks and samples

- `app/account_routes.py`: /study and /study/<deck> no longer need sign-in; `_study_decks()` lists owned decks then
  every other public deck (locked, with its sample size); new public `GET /api/study/<deck>/sample`.
- `app/catalog.py`: `STUDY_SAMPLE = 10`, `Product.sample_cards` (previews "sample") and `Product.study_sample`.
- `scripts/make_previews.py`: also writes "sample", the deck page's cards plus more up to 10.
- `templates/study.html`: lock macro; locked rail rows and group line; locked stage with "Sample N cards";
  sample counter; settings and download link only for owned decks. `templates/base.html`: Study in the nav for everyone.
- `static/study.js`: sample mode (`startSample`, `nextSample`, `sampleDone`), `showLocked()` when switching to a
  locked deck in place, no deck download or server calls for decks the user doesn't own.
- `static/style.css`: `.deck-group`, `.deck-link.locked`, `.deck-lock`, `.title-lock`, `.tray-locked`, `.tray-lock`,
  `.study-sample-count`, `.study-state-actions`.
- `tests/test_study.py`: the page opens signed out and unowned (locked), sample endpoint, every deck has samples.

## 2026-12-17, signed-in indicator in the nav

- `templates/base.html`: "Lost your link?" removed from the nav; signed in, "Signed in as <email>" sits where
  "Sign in" was, after "Your decks" (which now gets `aria-current` on /account).
- `static/style.css`: `.signed-in`, `.signed-in-email` (plain text, long addresses cut with an ellipsis; 44px on phones).
- `templates/signin.html`, `account.html`, `study.html`, `about.html`: no more links to /resend in their copy.
- `tests/test_study.py`: `test_nav_shows_who_is_signed_in_and_no_lost_link_tab`.

## 2026-12-16, the flip on every card

- `templates/_flip.html` (new): `word_tile()`, the face-down word tile for typeset sentences.
- `templates/_sample_card.html`: Japanese and Korean as tiles on deck pages; word tile for other scripts; 碰 on
  every card. `templates/product.html`: "More cards" use the word tile and a 碰 stamp.
- `templates/base.html`: pong on any card with a face-down tile; `placeCall()` keeps clear of text too.
- `static/study.js`: Japanese and Korean as tiles; `wordTile()` for other scripts; 碰 on every card.
- `static/style.css`: `.word-tile`; `.blank` styles removed.
- `scripts/make_daily.py`: `--fonts-only`; fonts also cover the Japanese and Korean sample cards
  (`static/fonts/noto-serif-{jp,kr}-daily.woff2` re-cut).
- `tests/test_shop.py`: `test_every_card_flips_the_same_way`.

## 2026-12-16, one tile flip for every language

- `templates/base.html`: `pong(card, delay)` called from the tap, one fixed-seed clack, no spoken 碰;
  `placeCall()` puts the 碰 stamp at a random clear spot in the tray with a random tilt.
- `static/style.css`: the tiles of a word turn and land together (`--stagger` and the `.col + .col` delays removed);
  `.call` placed by `--call-x`, `--call-y`, `--call-r`. `static/study.js`: calls `pong(null, 0.33)`.
- `tests/test_shop.py`: `test_tile_flip_is_the_same_for_every_language` (tiles on the home page, no speech, no stagger).

## 2026-12-16, revision page with a deck switcher

- `static/apkg.js` (new): reads an .apkg in the browser (zip, Anki's SQLite collection, audio sliced from the file).
- `templates/study.html`, `static/study.js`: `/study` lists every owned deck (`.deck-rail`) and switches in place;
  the deck comes from the .apkg (Cache Storage, download progress); audio plays word then sentence; the empty
  state for accounts with no decks; settings follow the open deck.
- `templates/base.html`: "Study" in the nav for signed-in users (in place of "Lost your link?").
- `static/style.css`: `.study-main`, `.study.has-rail`, `.deck-rail`, `.deck-switch*`, `.deck-list`, `.deck-link`,
  `.deck-name`, `.deck-due`, `.study-progress`; 60rem, hover and reduced-motion lines; a Hallmark "answered" line.

## 2026-12-16, owner public view

- `templates/base.html`: `.view-bar` (ink, sticky at the top) while an owner is in public view: Signed out,
  Signed in with decks (Buyer on phones), Exit. `templates/account.html`: a Public view block for owners.
- `static/style.css`: `.view-bar*`, `.view-btn`, `.view-exit`, `.view-long`/`.view-short`, `.public-view-form`;
  `.account-grid` now auto-fits; 40rem, hover and reduced-motion lines.

## 2026-12-16, study online and Your decks

- `templates/study.html` and `static/study.js`: the study screen on the felt (tray, Show answer, Again/Hard/Good/Easy
  with FSRS intervals, answer under the buttons, audio, keys Space, 1 to 4 and R, settings on the paper below).
- `templates/account.html` (Your decks, history export, sign out, delete), `templates/signin.html`.
- `templates/base.html`: "Sign in" or "Your decks" at the end of the nav; noindex on the new pages.
- `static/style.css`: `.study*`, `.rate*`, `.play`, `kbd`, `.library*`, `.account-*`, `.delete-form`, standalone
  `.btn-quiet:not(.btn)`; 60rem, 40rem, hover and reduced-motion lines; a Hallmark "answered" line.

## 2026-12-16, three sample cards on the felt

- `app/catalog.py`: `HERO_CARDS = 3` and `Product.hero_cards`.
- `templates/product.html`: `.felt-deck` with prev/next arrows, three slides and "Card N of 3"; "More cards" starts
  after the hero cards; the deck script (arrows, arrow keys, swipe, equal tray heights).
- `templates/_sample_card.html`: takes `slide` as well as `card`.
- `static/style.css`: `.felt-deck`, `.deck-slides`, `.slide`/`.on`/`.leaving`, `.redeal` and `deal-again`,
  `.deck-arrow`, `.deck-count`; 60rem, 40rem, hover and reduced-motion lines; a Hallmark "answered" line.
- `tests/test_shop.py`: three cards on the felt, the rest under "More cards".

## 2026-12-16, tug arrows follow scrolling

- `templates/index.html`: up arrow (previous deck) first, down arrow (next deck) second; 4s wait after a tug.
- `static/style.css`: nudges keyed on `.tug-up`/`.tug-down`. `tests/test_shop.py`: new labels.

## 2026-12-16, tug arrows

- `templates/index.html`: `.reel-controls` row with the toggle and `.reel-tug` (two `.tug` buttons, inline SVG
  arrows, `data-tug` -1/1); spring (`tug`, `frame`) in the reel script, per-row stretch, wrap via the copy, 6s
  hold after a tug; auto-steps and Tab-scroll wait while the spring runs.
- `static/style.css`: `.reel-controls`, `.reel-tug` (shown only with `.reeling`), `.tug` states (hover in the
  pointer block, press, focus), arrow nudges; phone word gap 12px; reduced-motion line.

## 2026-12-16, word sets

- `app/catalog.py`: `SAMPLE_MEANINGS` is four sets of five; `sample_words` is one list per set.
- `catalog.json`: four sets of words per deck (lists on one line each).
- `templates/index.html`: legend and word cells hold every set stacked (`.swap`, `.alt`, `data-set`); script
  changes set every third step; intro line reworded; dead copy of the script in the hero block removed.
- `static/style.css`: `.swap`/`.alt`/`.on`/`.off` fade-and-rise with a per-column delay (`--col`); tokens
  `--dur-swap`, `--swap-step`; `--reel-hold` 2560ms; reduced-motion line.
- `tests/test_shop.py`: every listed deck has a word for every meaning in every set.

## 2026-12-16, deck reel

- `catalog.json`: `sample_words` for every deck (eat, water, friend, tomorrow, good, in that order).
- `app/catalog.py`: `Product.sample_words` and `SAMPLE_MEANINGS`; `app/main.py` passes `meanings` to the home page.
- `templates/index.html`: Decks intro line, `.reel` with a meanings legend, `.reel-window` and `.reel-track`
  around the rows, words as a list with a meaning per word, "Show all N decks" toggle, the reel script.
- `static/style.css`: `.reel` grid with `subgrid` rows, `.reel-legend`, `.reeling` window (mask, fixed height from
  `--rack-h`), `.gliding` transition, `.reel-toggle`; tokens `--dur-reel`, `--reel-hold`; deck names at
  `--text-xl`; phone layout (no legend or tagline, meanings under words); reduced-motion line.
- `tests/test_shop.py`: every listed deck has a word for each meaning; the home page renders the reel.

## 2026-12-16, design pass

### Pass C, motion and interaction
- `static/style.css`: motion tokens `--dur-press`, `--dur-reveal`, `--dur-deal`, `--deal-step`; global
  reduced-motion kill replaced by a targeted block (crossfade flip, `call-fade` stamp, no deal, no press scale,
  `scroll-behavior: auto`); `scale(0.97)` press; all hover rules moved into one `(hover: hover) and (pointer:
  fine)` block (`.btn:not(:disabled):hover`, `.btn-quiet:not(:disabled):hover`); face-down tile lifts on hover;
  underline colour transitions on nav and deck names; `deal` keyframes with 40ms steps on `.tiles > *`; opacity and
  visibility crossfades for `.reveal-slot` and `.jp`, timed by `--reveal-at` (the landing on tile trays);
  colour fade on `.blank`; sticky `.product-about .section-title`; hidden reveal states scoped under `.js`, hint
  hidden with scripts off; `.file-name` wraps.
- `templates/base.html`: inline `<head>` script adds `js` to `<html>`.
- `templates/success.html`: "Download the deck" button, file name in the fine print.
- `DESIGN.md`: new, the design system as it stands.
- `screenshots/after/`: final screenshots, console log and layout-shift report.

### Pass B, robustness
- `app/main.py`: HTML exception handler (`ERROR_PAGES`) for browser requests; 401, `/webhooks` and non-HTML
  clients unchanged.
- `templates/error.html`: new.
- `templates/base.html`: skip link, `main#main`, font preloads, `fonts.css` linked directly, `theme-color`
  `#003a2a`, busy state for the Buy and resend buttons (reset on `pageshow` from the back/forward cache).
- `static/fonts/fonts.css`: "Alegreya Fallback" and "Hanken Grotesk Fallback" metric-matched faces.
- `static/style.css`: `@import` removed; fallbacks added to `--font-display` and `--font-body`; `.skip-link`,
  `.notice-actions`, `.btn[aria-busy]`.
- `templates/success.html`: deck named "Language: Product".
- `tests/test_shop.py`: `test_browsers_get_html_error_pages`.
- `docs/design-pass-2026-12-16/`: `metrics.py` (fallback metrics), `shoot.py` (screenshots and console),
  `shifts.py` (Slow 4G layout-shift harness).

### Pass A, structure
- `static/style.css`: `.point h2` replaces the dead `.point h3` rule; `.points` top padding `--space-2xl`;
  header hairline drawn at content width; `.reveal-slot` stacks the hint/cue and the answer; mini-card answer
  uses `visibility` in a reserved slot instead of `display: none`; 44px phone nav links; `text-wrap: pretty` on
  `.plain` and `.tags` items; 2px padding under `.blank`.
- `templates/_sample_card.html`: answer and hint wrapped in `.reveal-slot`.
- `templates/product.html`: mini-card answer and a "Show the answer" cue wrapped in `.reveal-slot`.
- `templates/success.html`: heading moved into the felt `page-head` band.
- `templates/index.html`: "Preview" button reads "Preview deck".
- `docs/design-pass-2026-12-16/AUDIT.md`: the combined audit.
- `screenshots/before/`: baseline at 390 and 1440 for 12 pages, console log and layout-shift report.
