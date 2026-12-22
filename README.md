# Cloze Enough

Anki vocabulary decks built from openly licensed data, and the shop that sells them.

**Live site:** https://cloze-enough.clozeenough.workers.dev

- [`decks/`](decks/README.md): the Python pipeline that turns open corpora and dictionaries into frequency-ordered
  Anki decks. One shared note type and design, with a builder per language family.
- [`website/`](website/README.md): the storefront. FastAPI and Jinja on Cloudflare Workers (D1 and KV), Stripe
  Checkout, Google sign-in, and an in-browser study page that reads `.apkg` files directly and schedules with FSRS.

Built decks are not in this repo.

## Licences

Decks use only CC0, public domain, CC BY and CC BY-SA sources, and are released under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Sources are credited on each deck's page
(`website/credits/`) and inside the deck. Fonts in `website/static/fonts/` are under the SIL Open Font License;
their licence texts are in the same folder.
