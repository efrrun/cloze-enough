# Notes for Claude

- Deck-building code and its data live under `decks/`. Keep other parts of the project (e.g. `website/`) in their own top-level folders.

- Every deck uses the single note type in `decks/pipeline/common.py` and the styles in `decks/pipeline/brand.py`. Do not create per-language note types or styles; add a script template in `brand.TEMPLATES` instead.
- Naming: decks "Cloze Enough: <Language> - <Product>", files "Cloze Enough - <Language> - <Product>.apkg", subdecks "NN Words a-b". Use ":" and "-", never "·".
- Licences: only CC0, public domain, CC BY, CC BY-SA. Skip NC, ND and unlicensed material (see `free_licence` in `decks/scripts/fetch_data.py`). Every new source gets a row in the tracker's Data sources tab and a line in the deck credits.
- No scraping of Google Translate or other services whose terms forbid reuse.
- After each change, add a dated line to the tracker's Update log tab and update the language's Status.
- A deck is never marked Ready until a native speaker has reviewed `native_review_sample.csv`.
- Never commit downloaded data or built decks (see .gitignore).
- Website: everything lives in `website/`. Each deck has an entry in `website/catalog.json` whose `file` must equal `brand.file_name(language, product)`, which a test checks. A deck gets a `stripe_price_id` (and goes on sale) only once it is Ready. When adding or renaming a deck product, update its catalog entry too.
