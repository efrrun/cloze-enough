# Website notes for Claude

- Everything for the storefront stays in this folder. Run commands from here.
- The look is the ivory mahjong design Ethan picked (Dec 2026): tokens at the top of `static/style.css` under the Hallmark stamp, fonts self-hosted in `static/fonts/`. Mahjong tiles are only for the sentence on the felt: Chinese on deck pages, plus the home page's daily Cantonese, Japanese and Korean sentences (one character per tile, from `previews/daily.json`; see README). Everything else is text. Never edit `decks/` from website work.
- Payments: Stripe Checkout with `managed_payments` enabled (Stripe is merchant of record). Never collect card details on our own pages, and never log or expose secret keys.
- Fulfilment must stay idempotent (keyed on the Checkout Session ID) and decided by the price Stripe charged, not by metadata.
- Run `pytest -q` before every commit; the `website-tests` workflow runs it too.
- Website changes that affect decks or prices get a line in the tracker's Update log, like any other change.
