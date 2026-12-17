# Cloze Enough

Anki vocabulary decks built from openly licensed data, one shared design for every language.

## Layout

Everything for building decks lives in `decks/`. Other parts of the project (such as the website) get their own top-level folders.

- `decks/scripts/fetch_data.py`: downloads the open data for the languages in `CLOZE_LANGS` (Tatoeba, English Wiktionary via kaikki.org, Wikimedia Commons audio, CC-Canto / CC-CEDICT for Cantonese).
- `decks/scripts/prep_yue_freq.py`: Cantonese word frequencies from HKCanCor and CTCPC (bundled with PyCantonese).
- `decks/pipeline/brand.py`: name, version, colours, fonts, deck naming, storefront link, and the seven script templates.
- `decks/pipeline/common.py`: the shared note type, deck assembly, credits card, QA report and native-review sample.
- `decks/pipeline/lang_*.py`: one builder per language family.
- `website/`: the storefront (FastAPI, Stripe Checkout with Managed Payments, downloads tied to Google accounts). See `website/README.md`. Tests run in `.github/workflows/website-tests.yml`.
- `.github/workflows/build-decks.yml`: run from the Actions tab (or `gh workflow run build-decks.yml -f languages="yue tgl vie"`). Built decks are paid content: they go to Google Drive (see `decks/README.md`), never to this public repo.

## Licence rules

Only sources that allow commercial use and adaptation: CC0, public domain, CC BY, CC BY-SA. Anything NC, ND or unlicensed is skipped, including audio. Decks are released under CC BY-SA 4.0 with a credits card inside each deck.

## Status

Tracked in the "Cloze Enough language tracker" Google Sheet (Languages, Deck templates, Data sources, Update log).
