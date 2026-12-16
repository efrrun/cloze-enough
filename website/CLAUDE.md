# Website notes for Claude

- Everything for the storefront stays in this folder. Run commands from here.
- The look is the ivory mahjong design Ethan picked (Dec 2026): tokens at the top of `static/style.css` under the Hallmark stamp, fonts self-hosted in `static/fonts/`. Mahjong tiles are only for the sentence on the felt: Chinese on deck pages, plus the home page's daily Cantonese, Japanese and Korean sentences (one character per tile, from `previews/daily.json`; see README). Everything else is text. Never edit `decks/` from website work.
- Payments: Stripe Checkout with `managed_payments` enabled (Stripe is merchant of record). Never collect card details on our own pages, and never log or expose secret keys.
- Fulfilment must stay idempotent (keyed on the Checkout Session ID) and decided by the price Stripe charged, not by metadata.
- Run `pytest -q` before every commit; the `website-tests` workflow runs it too.
- Website changes that affect decks or prices get a line in the tracker's Update log, like any other change.
- Design system: `DESIGN.md` (tokens, type, motion, components); dated design decisions in `DECISIONS.md`, per-file changes in `CHANGELOG.md`. Add to all three with every design change. Hover styles go in the `(hover: hover) and (pointer: fine)` block; every animation needs a line in the reduced-motion block; red stays on prices, Buy and the turned-over word only.
- Home deck rows show each deck's own words for the same five meanings (four sets in `SAMPLE_MEANINGS` in `app/catalog.py`); every catalog entry needs `sample_words`, one list per set, in that order (a test checks). The rows sit in an auto-stepping reel (see `DESIGN.md`, Deck reel).
- Accounts and online study (Dec 2026): Google sign-in (`app/google_auth.py`), sessions and ownership (`app/accounts.py`), FSRS scheduling on the server (`app/study.py`, `fsrs` package), pages `/signin`, `/account`, `/study/<deck>`. Study files live in KV under `study/<slug>/` (made by `scripts/make_study.py`) and are served only to owners: never put them, or `build/study/`, in the repo. Schema changes go in a new `migrations/NNNN_*.sql`; `app/db.py` applies the same files locally.
