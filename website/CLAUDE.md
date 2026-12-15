# Website notes for Claude

- Everything for the storefront stays in this folder. Run commands from here.
- The look is the ivory mahjong design Ethan picked (Dec 2026): tokens in `static/tokens.css`, fonts self-hosted in `static/fonts/`, page rules in `static/style.css` (its first lines are the Hallmark stamp). Mahjong tiles are for Chinese script only. Never edit `decks/` from website work.
- Payments: Stripe Checkout with `managed_payments` enabled (Stripe is merchant of record). Never collect card details on our own pages, and never log or expose secret keys.
- Fulfilment must stay idempotent (keyed on the Checkout Session ID) and decided by the price Stripe charged, not by metadata.
- Run `pytest -q` before every commit; the `website-tests` workflow runs it too.
- Website changes that affect decks or prices get a line in the tracker's Update log, like any other change.
