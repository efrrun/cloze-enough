# Design decisions

Dated entries for design changes to the storefront: what changed, why, which skill suggested it, and what was
rejected because it clashed with the set direction (ivory mahjong: jade felt band, ivory tile tray, red only on
prices, Buy and the turned-over word). The direction itself was chosen by Ethan on 15 Dec 2026; see
`DESIGN.md` and the Hallmark stamp at the top of `static/style.css`.






## 21 Dec 2026, the wash, after a real wash video (Ethan's reference)

- Went by stills from Ethan's video (4 and 10 per second; no way to play it here). In it, palms lie flat on the
  tiles and scrub in quick circles, the tiles under a palm move with it fast enough to blur, and tiles stop within
  about a tile once a palm leaves them. The palms now scrub in small circles as they travel round the pile, grip
  harder and are bigger, and the felt stops tiles sooner.
- Rejected: filling the tray as densely as the video's table. At our tile size the tray is three or four tiles
  tall, and a dense pile locked solid instead of washing.
## 21 Dec 2026, the new card's tiles are washed too (Ethan's request)

- **The new card's tiles are in the wash,** so it looks as if they just happen to land in the tray, instead of
  sliding in as a row behind a sweeping hand (which read like the answer cradle). At the end they are picked up
  slightly and set down in their places, passing over the other tiles rather than through them, while the hands
  draw the rest off to the nearer side.
- Rejected: landing them while still solid. Their order in the pile rarely matches the sentence, so solid tiles
  jammed against each other and never reached their places.
## 21 Dec 2026, the wash, faster and steadier (Ethan's feedback on PR 61)

- **Far too slow.** Palms travel 560px/s and grip harder (up to 2200px/s²); the pile turns about twice as fast
  in the playground's measure, and washing is back to 1.6s at least.
- **Too spinny.** Tiles are three times harder to turn (`spinWeight`), turning is capped at 0.9 rad/s, and a palm
  drags a tile near its middle, so tiles slide round with the pile instead of twirling.
## 21 Dec 2026, the wash: heavy tiles that circle as a pile (Ethan's feedback on PR 59)

- **Tiles passed through each other.** Contacts were soft impulses that the palms could overpower. They are now
  solved on positions over 8 substeps (deepest overlap measured about 1px), with the rim and the sweeping hand as
  walls.
- **Tiles moved too easily.** Tiles have weight: a palm can only accelerate a tile so much (1100px/s²), a knocked
  tile keeps sliding and slows on the felt, and turning is capped at 1.6 rad/s.
- **No circular motion of the pile.** The palms now grip and drag the outer tiles round the pile's edge, pressing
  slightly inward, and draw in from the tiles' first outline to a packed pile, so the whole pile turns; the middle
  moves only by knocks. Washing is 0.5s longer (2.2s at least) so the turn reads.
- Prototyped first in a standalone playground (new rule in `CLAUDE.md`); the values in `Wash.P` came from a
  search over palm speed, grip, gather, felt friction and packing, scored by how much the pile turned.
## 21 Dec 2026, the shuffle washes like hands (Ethan's feedback)

- **Some tiles spun fast and out of step with the rest.** The old loop pushed every tile within reach of a hand,
  pulled the whole pile to the middle, and gave glancing knocks an extra spin. Now the palms circle the pile's
  outline and reach only into the outer tiles, the way players wash mahjong tiles; the middle moves only by
  knocks; knocks carry friction at the real contact point; felt friction stops tiles; turning is capped at 2 rad/s.
- Washing is 0.4s longer (1.7s at least) so the palms get through about half a circle before the sweep.
- Kept: tray stays, other languages' tiles join, some face down, nothing turns over, new tiles slide into place.
- Hallmark checked for the motion rules (transform and opacity only, reduced-motion fallback); not a Hallmark
  run, since this edits an existing design in its own system.

## 21 Dec 2026, sampling decks you don't own (thread "Improve sample study experience for unowned decks")

- **Ethan asked** that people who don't own a deck see the tray and its animations as normal, with a clear sign
  they're in a 10-card sample, and only afterwards an overlay on the tray along the lines of "Enjoyed this deck?
  You can purchase it here:", and that the tray never shifts whether sampling, shuffling, studying or switching.
- **The sample starts by itself.** The greyed tray with a lock and a "Sample 10 cards" button went: a deck not
  owned deals its sample straight away, so switching to it gets the full shuffle into real tiles. The lock
  stays on the title and in the deck list.
- **The marker is an outlined tag where the counts go**, "Free sample: card 3 of 10", so the bar keeps one line and the
  tray doesn't move. Rejected: a ribbon or badge on the tray (it would cover tiles, the thing Ethan wanted
  seen).
- **The end is a veil, not a new screen.** The last card stays under felt at 93% with a slight blur, the offer on
  it, Buy in red (red is allowed on Buy) with the price, linking to the deck page where sign-in and checkout
  already live. Decks not yet on sale say so and offer the deck page instead. Rejected: checkout straight from
  the veil (it would skip the deck page's sign-in step and its terms).
- **The tray stays put** because every stage state now starts with its tray at the top; the old states had the
  tray under padding or no tray at all, which made it jump by a few px on every change.

## 17 Dec 2026, study audio on request (thread "Add audio controls and shortcut labels to study")

- **Ethan asked** that the back of the card and the example sentence stop playing by themselves, with buttons to
  play them, one volume slider for every recording, and the shortcut keys written on Again, Hard, Good and Easy.
- **Nothing plays on reveal.** The existing "Play the word" and "Play the sentence" pills stay and now show their
  keys (`W`, `S`); `R` (replay what last played) went, since nothing plays first. The clack stays: it is the
  tile landing, not a recording, and the slider leaves it alone.
- **The slider sits beside today's counts**, not in the answer, so it stays put while cards change. It runs the
  recordings through a Web Audio gain, because iPhones ignore an audio element's own volume.
- **Key labels are small outlined `kbd`s** after each button's name, the same as "Show answer Space", and hide
  under 40rem where there is no keyboard. Rejected: a separate legend row under the buttons (one more line on
  the felt for something the buttons can say themselves).


## 17 Dec 2026, purchases tied to Google accounts (thread "Tie deck downloads to Google accounts")

- **Ethan asked** for every purchase and download to belong to the buyer's Google account, no 30-day or
  10-download limits, and owner tools to check one buyer's access (his own owner account sees every deck, so it
  couldn't show whether his real CA$5.60 Japanese purchase was filed).
- Buying now starts with Google sign-in on the deck page, so checkout always carries the account
  (`client_reference_id`). `/checkout` still accepts a signed-out post (the deploy's live checkout check uses
  one); such orders are filed by verified email at sign-in, or when the buyer opens the thank-you page or the
  download link while signed in (holding either proves the purchase). An order is never moved out of an account
  except by the owner.
- Customer lookup is an app screen for one person, built from the `/admin` table styles; problems and notes
  are told apart by the rule colour and a "Problem"/"Note" word, never red (red stays on prices, Buy and the
  turned-over word). It lives behind the owner's Google sign-in rather than the `/admin` password.
- New public view "Your own purchases": the owner's account with only what it really bought.
## 17 Dec 2026, study page open to everyone, locked decks (thread "Open study page to everyone with deck locks")

- **Ethan asked** for the study tab to work signed out and signed in with or without decks, looking the same;
  decks not bought get a lock icon and a grey-out, and a button samples 10 cards.
- /study lists every deck: the user's own first, then the rest under "Not yours yet: try a sample" (signed out,
  "Try a sample of any deck"). Locked rows set the name in regular weight and the felt's second ink with a small
  lock before it, and say "Locked" where an owned deck says "3 due". The grey is `--color-felt-ink-2`, never red.
- A locked deck's stage is the tray greyed out (35% opacity, greyscale) with a lock on it, "You don't own X yet",
  one ghost button "Sample N cards", and text links "See the deck" and, signed out, "Sign in if you bought it".
  The title carries the same lock; the New/Learning/Review counts give way to "Sample card 3 of 10".
- Sample cards are Cloze cards on the same tray and buttons; answers never reach the server, Again sends the card
  to the end. They come from `previews/<slug>.json` ("sample", else the deck page's cards), never from the .apkg.
- Rejected: a sign-in wall in front of the page (Ethan wants it open), and blurring real cards behind the lock
  (would need the paid card text in the page).

## 17 Dec 2026, signed-in indicator (thread "Replace lost-link tab with signed-in indicator")

- **Ethan asked** for purchases to be tied to Google sign-in instead of the "Lost your link?" tab, and for
  "Signed in as <email>" in place of the Sign in text. The tab is gone; /resend still answers so old emails work.
- The indicator is plain text in the nav's own face and colour, the email one step brighter (felt ink), not a
  link or a pill: "Your decks" stays the way into the account. Long addresses are cut with an ellipsis and the
  full one is in its title. Hallmark was consulted; as a change to an existing design it followed the project's
  own system rather than a new run.

## 16 Dec 2026, the flip on every card (thread "Make the tile flip consistent across languages")

- **Ethan saw** today's Japanese card fade in with no dust and asked for absolutely everything to match. Deck
  pages only flipped for Chinese: Japanese, Korean and every other script faded a red word into an underline,
  as did the "More cards" list and the study page.
- **Japanese and Korean sentences are now tiles everywhere** (deck pages and study), like Chinese. The tile
  fonts are cut to the daily sentences plus those decks' sample cards (`make_daily.py --fonts-only`).
- **Other scripts get a word tile**: the missing word sits on one face-down tile as wide as the word, set in
  the line of text. It is the same `.tile.turn`, so the lift, turn, landing, dust, 碰 stamp and clack match.
  Rejected: tiles per letter for alphabetic scripts (long words would fill the tray, and mahjong tiles carry
  characters, not letters).
- The 碰 stamp now keeps clear of text as well as tiles, so it can sit on any card.

## 16 Dec 2026, one tile flip for every language (thread "Make the tile flip consistent across languages")

- **Ethan asked** for the flip to be the same whatever the day's language, keeping yesterday's Chinese flip and
  sound, with the 碰 purely visual and landing in a random spot on the tray each time.
- **All tiles of the word turn together.** Korean and two-character Chinese and Japanese words used to turn one
  tile after another (90ms apart), so Korean days looked different from one-character days. Now every word turns
  like yesterday's single Chinese tile, and lands once.
- **碰 is only seen.** The device voice saying 碰 is gone: it depended on which voices the device had (and some
  browsers load the voice list late), so it came and went. The stamp now lands at a random clear spot in the
  tray, off every tile, with a random tilt of up to 12 degrees.
- **One clack, the same every time.** The noise burst is made once from a fixed seed instead of fresh random
  noise per flip, and the sound starts from the tap itself (timed on the audio clock to land at 330ms), so
  browsers no longer mute the first flip.
- The daily sentences stay Cantonese, Japanese and Korean only, so the home page always has tiles (a test checks).

## 16 Dec 2026, revision page with a deck switcher (thread "Build the flashcard study page")

- **Ethan asked** for a page just for flashcard revision, a simpler Anki, where buyers switch between the decks
  they own, reading the .apkg directly and keeping all the audio.
- **Built on the existing study screen** (FSRS on the server, tray, answer buttons) rather than a new one, so
  progress already saved carries over. `/study` is the page; `/study/<deck>` opens it on one deck.
- **A deck list beside the card, like Anki's**, not a dropdown: Anki users expect to see every deck with its due
  and new counts at once. One line a deck so 16 fit on a laptop screen; on phones it folds under "Switch deck"
  because the card has to be the first thing on a small screen. Hallmark app-screen rules: the open deck is
  marked by fill and an ivory bar, not the accent (red stays on prices, Buy and the turned-over word).
- **The .apkg is read in the browser**, not converted on the server: Workers' free plan allows 10ms of CPU a
  request, too little to open an SQLite file, and the browser can keep the file for next time. No library: a
  zip reader and a read-only SQLite reader are about 250 lines and checked byte for byte against Python's
  sqlite3 on all 16 built decks (every card id, field and recording identical). sql.js would add about 700 KB
  of WebAssembly for the same result.
- **Audio like the back of the Anki card**: the word's recording, then the sentence's, on reveal; R replays both.
- Rejected: preloading every deck in the list (up to 22 MB each); a second set of study files per deck (the old
  `cards.json` and audio packs), now dropped so the .apkg is the one source.

## 16 Dec 2026, three sample cards on the felt (branch `felt-examples`)

- **Ethan asked** for two more example cards on each deck page's felt, three in all, with < and > arrows beside
  the card to step through them.
- The three are the first three preview cards; "More cards" now starts at the fourth, so no card shows twice
  (five below for most decks, four for Vietnamese).
- **Arrows beside the tray, out in the gap and gutter.** Inside the column they cost the tray about 110px and
  Cantonese sentences wrapped to a second row of tiles. Pulling the deck out by one arrow plus 12px on each side
  keeps the tray as wide as before. On phones there is no room beside it, so the arrows go above the tray, with
  the count between them, where they stay next to the card whatever its length.
- **Nothing moves between cards**: the slides share one grid cell (the felt is as tall as the tallest card) and
  every tray takes the tallest tray's height, so the arrows stay under the pointer.
- Looping, not stopping at the ends: three cards is a short loop and a dead arrow on card 3 reads as broken.
- Arrows are quiet outlines on the felt (like `.btn-ghost`), not red: red stays on prices, Buy and the turned word.
- Hallmark sloplint (render, Cantonese deck page): no new findings. Gate 58 (words a screen) and 39b (the tray as
  one tap target, waived) are as before.

## 16 Dec 2026, tug arrows follow scrolling direction (branch `tug-natural`)

- Ethan: flip the arrows to match natural scrolling. The down arrow now shows the next deck (the list moves up,
  as when scrolling down a page), the up arrow the previous one. Up comes first, labels "Previous deck" and
  "Next deck". Hover and press nudges follow the arrow's own direction (`.tug-up`, `.tug-down`).
- The wait before auto-stepping resumes after a tug is 4s (was 6s).

## 16 Dec 2026, arrows that tug the reel (branch `reel-tug`)

Ethan asked for up and down arrows by the carousel that "yank" or "tug" the decks with some physics before they
settle into their slots.

- **A real spring, not a CSS curve.** A damped spring run frame by frame (stiffness 420, damping 15, so about a
  30% overshoot and a bounce), with a 900px/s kick per press. Presses add up, so mashing the button pulls
  several decks and the spring catches it. A cubic-bezier overshoot was rejected: it can't take a second press
  mid-flight without a jump.
- **The rope feel.** While it moves, rows further from the middle trail behind by up to 16px, so the list
  stretches on the pull and bunches on the bounce, then lines up again when it settles.
- **Arrows under the reel, right-aligned, opposite "Show all".** Round 48px buttons in the ink outline used for
  quiet buttons, arrow in tile green; not red, which stays on prices and Buy. Down pulls the decks down (the one
  before comes in at the top), up pulls them up. The arrow inside nudges in its direction on hover and press.
- Wrapping round the ends uses the same hidden second copy of the list as the auto-step, so pulling down from
  the first deck lands on the last one without a jump. Auto-stepping waits 6s after a tug.
- Reduced motion and no JS: the reel never starts, so the arrows never show and every deck is listed.

## 16 Dec 2026, reel faster, word sets that change (branch `word-sets`)

Ethan asked for a 20% shorter pause between steps, and for a tasteful way to change the example words; he
expected a sideways conveyor belt to be tiring to watch, and asked for options.

- **Hold 3.2s to 2.56s** (20% less); the glide stays 900ms.
- **Four sets of five meanings, changed in place.** A sideways belt was rejected: two directions of motion at
  once (rows rising, words sliding) is busy, and words that never stop can't be read. Flipping each word like a
  tile was rejected too: 20 to 30 flips at once is noisy, and tiles belong to the felt. Instead, every third step
  and only while the list holds still, the legend and all words fade up and out and the next set fades up and in,
  one column at a time (60ms apart), so the change reads as one wave from left to right. Only one thing moves at a
  time. The sets stack in the same grid cells, so column widths are fixed by the longest word in any set and
  nothing jumps.
- Sets: eat/water/friend/tomorrow/good; buy/money/today/work/car; read/book/house/sleep/night;
  go/see/rain/father/hot. Each word checked in the six decks' word lists. "New" and "small" were dropped
  (Tagalog `bago` is listed as "before", Cantonese has no plain "small"), "year" too (Korean lists only 해).
- The intro line no longer lists the meanings, since they change: "Every deck shows its own words for the same
  meanings, so you can compare them."
- Fixed: PR 29 put a dead copy of the reel script in the hero block as well (a replace that hit two places).

## 16 Dec 2026, deck reel and shared sample meanings (branch `deck-reel`)

Ethan passed on a suggestion: the example words on the home page's deck rows should mean the same thing in every
deck. He also asked for the deck list to scroll through on its own, 3 to 5 decks at a time, so the page stays short
as more decks arrive, with something nicer than a plain scroll bar. Hallmark (project rule), redesign of the Decks
section only; the look, palette and type are unchanged.

- **Same five meanings everywhere:** eat, water, friend, tomorrow, good. Picked because every built deck (all 17
  languages in build run 32, not only the six on the site) has a common, unambiguous word for each, mostly in
  its first 400 words. Korean has no single "happy" and Swedish no "house" or "book" in its list, which ruled
  those out. Tagalog "good" is `mabuti` (maganda leans "beautiful"); Vietnamese "friend" is `bạn`.
- **The words line up as a table.** The rows share one column grid through `subgrid`, so a small legend over the
  words column names each meaning once and every deck's word sits under it. That makes the comparison the point
  of the section. Phones drop the legend and put the meaning under each word.
- **A reel that steps, not a marquee.** Four rows show (three on phones); every 3.2s the list rises one row
  (900ms ease-in-out) and loops, with the window's edges faded. A constant drift was rejected: text that never
  stops is hard to read and hard to click. It holds still on hover, on focus, for 8s after a touch, and in a
  hidden tab; a deck reached by Tab glides into view. "Show all N decks" stops it and lists every deck, which is
  also the WCAG 2.2.2 pause control. No dots or arrows: Hallmark bans decorative status dots, and arrows would
  turn it into a slideshow.
- **Fallbacks:** no JS, or reduced motion, lists every deck as before. The reel only starts when there are more
  decks than rows in the window.
- Deck names in the rows drop from `--text-2xl` to `--text-xl` so "Cantonese: Spoken 2000" fits on one line next
  to the words.

## 16 Dec 2026, design pass (branch `design-pass-2026-12-16`)

Skills used for craft only, not for the look: Hallmark (project rule), Impeccable 4.13 (critique, audit, layout,
typeset, polish, harden, optimize, animate, and its `detect` engine), Taste 2.5 (copy-lint and the consistency
checker), Emil Kowalski (design-eng, review-animations, improve-animations, find-animation-opportunities,
fix-layout-shift). The full prioritised audit is `docs/design-pass-2026-12-16/AUDIT.md`.

### Pass A, structure
- **Point headings styled as what they are.** The three points are `h2` but the CSS targeted `.point h3`, so they
  fell back to the browser's 1.5em. Now `.point h2` at `--text-title`, ink, which is how the approved preview
  looked. (Taste heading-scale, Impeccable typeset.)
- **More room between the felt and the points** (40px to 64px), so the first section isn't pinned to the band
  while Decks gets 120px. (Impeccable layout, rhythm.)
- **Header hairline on the content edges.** It ran past them by a gutter on each side. (Taste container-edges.)
- **Hint and answer share one slot** on the felt card, and the mini cards get a small "Show the answer" cue in
  the answer's slot. The felt card had a 60px hole where the hidden answer was reserved, and the mini cards grew
  and pushed their neighbours when revealed. Now neither moves nor leaves a gap. (Emil fix-layout-shift,
  Impeccable layout.)
- **Phone nav links 44px tall.** They were 36px. (Impeccable adapt/audit, touch targets.)
- **Thank-you page gets the felt title band** like every other page; it was the only page without it, at the
  peak of the purchase. (Impeccable critique, peak-end.)
- **"Preview" became "Preview deck"** (Taste copy-buttons: a verb and an object). Hero copy is unchanged.
- `text-wrap: pretty` on list items, 2px under the blank's text. (Impeccable detect: straggler, cramped-padding.)

### Pass B, robustness
- **Error pages in the site's own layout.** A missing page or a refused checkout used to show raw JSON on a white
  page. Browsers now get `templates/error.html` (felt title band, one sentence, a way back); webhooks, the admin
  login prompt and non-browser clients still get FastAPI's JSON. (Impeccable harden: API errors; critique: error
  recovery.)
- **No more text jumping when fonts arrive.** `fonts.css` is linked from `<head>` instead of `@import`ed from
  `style.css` (one less request in the chain), the two Latin files are preloaded, and metric-matched fallback faces
  (Times New Roman / Arial, scaled with `size-adjust` and ascent/descent overrides computed from the font files)
  hold the line boxes until the real fonts swap in. Measured on Slow 4G with a cold cache: CLS went from 0.23
  (Vietnamese deck, phone), 0.20 (Vietnamese deck, desktop), 0.085, 0.066 and 0.04 to 0 on every page checked.
  (Emil fix-layout-shift: fonts; Impeccable optimize: fonts.)
- **Skip link** ("Skip to content"), shown on the felt when a keyboard user tabs to it. (Taste checker skip-link,
  Impeccable audit.)
- **Buy and resend buttons can't be pressed twice:** they say "Opening checkout…" / "Sending…" and come back if
  the buyer returns with Back. (Impeccable harden: concurrent operations.)
- **`theme-color` matches the felt** (`#003a2a`; it was `#0b3a2c`), so a phone's browser bar is the same green.
- The thank-you page names the deck the way the rest of the site does ("Cantonese: Spoken 2000").

### Pass C, motion and interaction
- **Press feedback:** buttons scale to 0.97 over 160ms with the site's strong ease-out, instead of dropping 1px.
  (Emil design-eng: buttons must feel responsive.)
- **Hover only for a mouse.** Every hover style moved into `@media (hover: hover) and (pointer: fine)`, so a tapped
  tile or card on a phone doesn't stay lit. (Emil: touch hover.)
- **The face-down tile rises 3px on hover**, inviting the tap. The card stays still; only the tile moves.
  (Impeccable animate: hover moves a child; Emil find-animation-opportunities.)
- **Link underlines fade in** on the nav and deck names instead of popping, with no layout change. (Taste
  motion: underlines draw.)
- **Reveal choreography.** The red word fades in (200ms); the hint fades out (120ms) and the answer fades in as the
  tile lands (330ms), or right after the hint on cards without tiles, so the two never overlap. (Emil
  improve-animations: crossfade, asymmetric timing.)
- **The deal.** On load, the tiles drop into the tray one after another (260ms each, 40ms apart, about 0.8s in
  all for eight tiles), once. It gives the first screen one entrance that belongs to the mahjong table.
  (Taste: the hero enters once; Emil: stagger 30-80ms.) The flip stays the one signature moment.
- **An intentional reduced-motion path** replaces the global 0.01ms kill: the tile crossfades from face down to face
  up in place, the 碰 stamp fades, nothing is dealt, buttons don't shrink. Before, the flip snapped and then the
  tile went blank for 210ms because the face swap's delay survived the kill. (Impeccable audit: motion
  sensitivity; Emil: reduced means gentler, not none.)
- "What's on each card" stays in view (sticky) beside its longer text on wide screens, instead of leaving an
  empty column.
- **Works with scripts off.** A one-line script in `<head>` adds `js` to `<html>`; the hidden answer states only
  apply under `.js`. With scripts off the answer sits under the sentence and the "Tap to flip" hint is gone,
  instead of a puzzle you can't solve. (Hallmark Floor 7 / gate 62, found by sloplint.)
- **The thank-you button reads "Download the deck"** with the file name in the fine print under it. The old label
  (the whole file name) ran 240px off a 375px phone screen. (Hallmark sloplint render tier, gate 34.)
- **Kept** the existing easing (`--ease-out` 0.16, 1, 0.3, 1 is already a strong ease-out) and the 420ms flip.
  Emil's rule keeps UI motion under 300ms, but the flip is a rare, deliberate moment (his "rare/first-time: can
  add delight" row) and Ethan approved its timing in PR 23.

### Open, for Ethan
- Hallmark's sloplint (render tier, run on the live pages) still FAILs gate 58, "about 80 words a screen", on the
  deck pages (155 to 160 words where "What's on each card" sits), the home page (134, the three points), About
  (238) and the thank-you page (120). The same FAILs were there before this pass. Fixing them means cutting
  factual copy, which these skills say to ask about first. The easiest cut: the three bullets under "What's on
  each card" repeat the paragraph below them.
- Hallmark gate 79 (empty felt under the home hero at 1440x900, 215px) is the hero's fold height; it reads as
  breathing room around the tray, so it stays.

### Rejected because they clash with the direction
- Impeccable `cream-palette`: the ivory ground is the tile face, chosen by Ethan.
- Impeccable `hard-offset-shadow` on tiles: the hard 5px and 9px offsets draw the tile's bone layer and green back.
- Taste "one section per screen", "hero alone on the first screen", photographs, a dealt palette and pairing,
  "h1 names the category": the layout, imagery, fonts, colours and head are Ethan's picks.
- Taste `hidden-content` on the hidden answer: the hidden word is the puzzle.


## 2026-12-16, study online and Your decks (Hallmark, app-screen scope)

- **The felt is the study surface.** The card sits in the same ivory tray as the deck pages; Chinese words and
  sentences are tiles, and on Cloze cards the missing word is face down and turns over on Show answer, with the
  same dust, 碰 and clack. Other scripts are typeset in the tray.
- **The answer goes under the buttons,** so Show answer and the four answer buttons sit in one place and never move
  when the answer appears. Space reveals, then counts as Good (as in Anki); 1 to 4 answer.
- **Answer buttons are ivory outlines, never red.** Red stays on prices, Buy and the turned-over word. Each shows the
  interval FSRS would give (computed without fuzz; the saved due date has fuzz, as in Anki).
- **One new card per word a day** (Anki's sibling burying), so the Cloze card never follows the Recognise card that
  gave its answer away.
- **States drawn:** loading, cards not uploaded yet, no JavaScript, done for today (with the next due time),
  failed to load (Try again), and an answer that didn't save (kept and retried with backoff; leaving the page
  warns).
- **Your decks** is ruled rows on paper, not cards: name, Study online, Download for Anki. Account actions (history
  CSV, sign out, delete with "type delete") sit in three columns below.

## 2026-12-16, owner public view (Ethan's request)

- Owners (OWNER_EMAILS) can see the site as a signed-out visitor or as a signed-in buyer who owns every listed
  deck, from Your decks. A sticky **ink** bar sits above the felt while it's on, so it never reads as part of the
  page; the current view is a filled pill, Exit is a plain link. Phones keep it to one 52px row (Signed out,
  Buyer, Exit).
- Buyer view owns every non-hidden deck (none are on sale yet, so "only what was bought" would show nothing) and
  hides owner extras. Study answers in buyer view still save to the owner's own progress.

## 2026-12-17, the study cradle (Ethan's request)

- After each answer the next card swings in from the right and knocks the answered one out to the left, like the
  end balls of a Newton's cradle, so answering feels like a hit, not a page swap. Both start together and the old
  card always leads, so they never overlap; the stage clips them at its edges.
- The arcs are small (20px up, 3° tilt) so the tray still reads as resting on the felt; the incoming card
  rebounds 10px once and settles, no spring.
- Show answer appears at once; the swing never delays the next answer. Answering mid-swing cuts the old swing.
- Reduced motion: a crossfade in place.

## 2026-12-17, the deck-switch shuffle (Ethan's request)

- **Switching decks washes the tiles,** as at a mahjong table: the card on screen becomes one tile in a pile of
  word tiles from other languages, the pile swirls and closes up face down, and one tile turns face up on a word in
  the new deck's language, named under it. The words are each deck's home-page sample words (`pile_words()` in
  `app/catalog.py`), so the pile says the same few meanings in many languages.
- **It reuses the card flip** (`wordTile()`, the same lift, dust and clack) so it reads as the same table, but the
  faces are tile ink, not red: red stays on a card's turned-over word.
- **It never slows the switch:** the new deck loads underneath while it plays (about 2.3s), and the card is dealt
  as the layer fades. Reduced motion skips it.

## 2026-12-17, the shuffle reworked (Ethan's feedback)

- **The tray stays and its own tiles are washed away,** so it reads as swapping the tiles in the tray for new
  ones, not swapping cards. Tiles collide like real ones (a small rigid-box physics loop, transform only) and never
  flip; some of the incoming tiles are face down from the start. The new card's tiles slide into their places.
- Words in every script are tiles in the wash. Typeset words in the tray (until the tray itself puts every word on
  a tile) become tiles at the spot where each word sat.


## 2026-12-17, the cradle keeps the tray; every word on a tile (Ethan's request)

- **The tray stays; the tiles change.** Ethan wanted the feel of tiles being swapped on the table, not the whole
  tray changing, so the new tiles slide in from the tray's right edge and knock the old ones out to the left.
  Tiles collide and slide; they never turn over. Replaces the whole-tray swing from earlier today.
- **Every word on a tile in the study tray,** whatever the script: CJK one character a tile as before, other
  scripts one word a tile, punctuation left on the tray beside the words. The cloze blank is one face-down
  word-wide tile in the same row. Deck pages and the home page keep typeset sentences for now.

## 2026-12-22, a sources table on every deck (Ethan's request)

- **Generated, not written.** The table comes from the credits file the pipeline writes with each deck, so it can't
  drift from what the deck really uses, and a new deck needs one command.
- **A plain ruled table at the end of the page,** in the usual text and link colours: it is reference, so it sits after the cards and
  carries no red and no tiles. Names of the people who recorded words fold away, since some decks have dozens.
- **Totals per person, not file names,** because the file names would list the deck's words in a public repo. The full
  list stays on the deck's own credits card.
- Recordings whose author Wikimedia Commons doesn't give are shown as "Author not named", not left out.


## 2026-12-22, pictures of the real Anki app on deck pages (Ethan's request)

- **Real screenshots, nothing mocked.** The final builds run in Anki's desktop app and its window is captured, so
  buyers see the exact format. No drawn window frame or device around them.
- **Only public sample cards** appear (from `previews/`), since this repo is public.
- **Anki's own colours stay**, its orange and blue included: the red rule covers our interface, not a picture of
  another app.

## 2026-12-22, a search for the decks (Ethan's request)

- **It filters the list that's already there** instead of opening a results page: the rows hold what a buyer compares, and
  the reel only shows four decks at a time.
- **New decks need nothing.** Language and product come from the catalog; `search_terms` only adds other names people type.
- **"Search" in the nav, not a field on every page:** the felt band stays as it was, and there is one search to learn.
- Rejected: matching taglines and features. Every deck says "common words" and "audio", so they'd match nearly everything.
