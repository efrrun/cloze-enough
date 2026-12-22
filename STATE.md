# State of Cloze Enough

Overwrite this file (40 to 70 lines) when a task ends; never append. Last written 21 Dec 2026 (deck-switch wash rework).

## Current milestone

Selling and studying the first 16 decks online. Every catalog deck is Ready at CA$5.00:
Cantonese, Tagalog, Vietnamese, Mandarin, Japanese, Korean, Spanish, French, German,
Portuguese, Italian, Dutch, Swedish, Russian, Ukrainian, Polish. Next decks waiting on
native reviews: Turkish, Indonesian, Greek.

## Last verified state of main (21 Dec 2026)

- Head `092eb12` (PR 59). Website tests (pytest, 96) pass on PR 58's head.
- PR 58, merged: on /study a deck you don't own deals its 10 free sample cards on the normal
  tray (no lock over it), tagged "Free sample: card 3 of 10"; after the last card a felt veil
  says "Enjoyed this deck?" with Buy (or See the deck) and Sample again. Every stage state puts
  its tray at the top of the stage, so the tray never moves. `smoke_test.sh` now looks for
  `data-autosample` on the study page.
- PR 59, merged: deck-switch shuffle, palms wash the pile from its edge, no fast or
  out-of-step spins.
- Wash rework (after Ethan's feedback on PR 59): heavy tiles, contacts solved on positions (no
  passing through), palms drag the pile round so it circles as a whole. Then made faster
  (palms 560px/s) and less spinny (spinWeight 3, max 0.9 rad/s). The new card's tiles are
  washed too and set down in their places at the end; the rest are drawn off the sides.
  Then the palms scrub in quick small circles, after Ethan's reference video. Tune it in the
  playground in project files `shuffle/wash-playground.html`, then copy `Wash.P` values.
- "Website on Cloudflare" (worker-smoke, then deploy) passed on PR 58's merge (run 114);
  run 116 for PR 59 was still running when this was written.
- Earlier: study cradle (PR 56), 10-card samples for all 16 decks (PR 57), shuffle rework (PR 55).

- 22 Dec: "Sources and credits" table on every deck page and the study page, from
  `website/credits/<slug>.json` (made by `website/scripts/make_credits.py` from the build's
  `CREDITS_AND_LICENCE.txt`; a test requires one per catalog deck). Turkish, Indonesian and
  Greek already have theirs, ready for when they're listed.
- 22 Dec: "In the Anki app" on every deck page: three real screenshots per deck in `website/static/shots/`, taken by
  `website/scripts/anki_shots.py`. Swahili, Persian and Hindi need theirs once they have catalog entries and previews.
- 22 Dec: deck search on the home page ("Search" in the nav, `website/static/deck-search.js`). It finds new catalog decks by
  language by itself; add `search_terms` in `catalog.json` for other names people type.
- 22 Dec: Swahili - Core 2000 has its own builder (`decks/pipeline/lang_swh.py`): 2,000 words, all with a sentence.
  Native review skipped at Ethan's request; no catalog entry yet.

## Next tasks

1. Find why the Build decks and worker-smoke CI fail. As of 21 Dec, the last five Build decks
   runs (67 to 71, 17 Dec) passed and worker-smoke passed on main after PR 58's smoke-test
   fix (it failed on PR 58's first push, which looked for the old "Sample" button). Look at
   the failing runs Ethan has seen.
2. Get native reviews of `native_review_sample.csv` for Turkish, Indonesian and Greek, then
   mark them Ready, build, and add catalog entries.
3. Clean up stale branches (62 on the remote). Leave `builds` alone: it's Ethan's call.

## Open blockers

- Stripe: the QST (Quebec sales tax) ID still needs entering in the Stripe Dashboard (Ethan).
- GitHub password change (Ethan).
- Failing builds: see next task 1.

## Notes

- The `builds` branch still exists on the remote and must never receive builds. Its older
  commits may hold built decks (paid content in a public repo). Don't delete it without Ethan.
  Its last contents are backed up in the project files under `decks/builds-backup/`.
- Builds publish to Google Drive, "Cloze Enough/Deck builds" (`out/<code>/`, `out_noaudio/<code>/`).
- The site deploys from `main` via "Website on Cloudflare"; the design system is
  `website/DESIGN.md` (ivory mahjong: jade felt, ivory tile tray, red only on prices, Buy and
  the turned-over word).
