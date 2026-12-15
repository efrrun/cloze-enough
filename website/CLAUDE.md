# Website notes for Claude

- Everything for the storefront stays in this folder. Run commands from here.
- Colours and fonts mirror `decks/pipeline/brand.py`; if those change, update `static/style.css` to match. Never edit `decks/` from website work.
- Payments: Stripe Checkout with `managed_payments` enabled (Stripe is merchant of record). Never collect card details on our own pages, and never log or expose secret keys.
- Fulfilment must stay idempotent (keyed on the Checkout Session ID) and decided by the price Stripe charged, not by metadata.
- Run `pytest -q` before every commit; the `website-tests` workflow runs it too.
- Website changes that affect decks or prices get a line in the tracker's Update log, like any other change.
