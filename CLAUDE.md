# Notes for Claude

Read `STATE.md` first. When a task ends, overwrite it (40 to 70 lines) with the current state; never append.

## Stack

- Decks (`decks/`): Python 3.12, genanki, plus per-language tools (pycantonese, jieba, OpenCC, SudachiPy, kiwipiepy) and ffmpeg via imageio-ffmpeg. Built by the "Build decks" GitHub Actions workflow and published to Google Drive.
- Website (`website/`): FastAPI with Jinja templates, plain JS and CSS (no build step), Stripe Checkout, FSRS scheduling (`fsrs`). Runs as a Python Cloudflare Worker with D1 (SQLite migrations in `website/migrations/`) and KV; locally with uvicorn.
- CI: `.github/workflows/build-decks.yml` (decks), `website-tests.yml` (pytest), `website-cloudflare.yml` (worker smoke test, then deploy on `main`).

## Directory map

- `decks/pipeline/`: the build (`run.py`, `common.py` note type, `brand.py` styles and names, `lang_*.py` per language, `overrides/`).
- `decks/scripts/`: data fetching (`fetch_data.py`, `prep_yue_freq.py`) and publishing to Drive (`publish_build.sh`, `drive_upload.gs`).
- `website/app/`: the FastAPI app (`main.py`, `catalog.py`, `accounts.py`, `study.py`, `owner.py`, ...).
- `website/templates/`, `website/static/`: pages, `style.css` (design tokens under the Hallmark stamp), `study.js`, `apkg.js`, fonts.
- `website/scripts/`: previews, study ids, Stripe prices, Cloudflare resources, `smoke_test.sh`.
- `website/worker/`, `website/migrations/`, `website/tests/`, `website/catalog.json`, `website/previews/`.
- Design records: `website/DESIGN.md`, `website/DECISIONS.md`, `website/CHANGELOG.md`; website rules in `website/CLAUDE.md`.

## Commands

- Website tests (run from `website/` before every commit): `pip install -r requirements-dev.txt`, then `pytest -q`.
- Website locally: `cd website && uvicorn app.main:app --reload` (copy `.env.example` to `.env` first).
- Worker smoke test (what CI runs): `bash website/scripts/smoke_test.sh http://localhost:8787` against `pywrangler dev`.
- Decks: from `decks/`, `python scripts/fetch_data.py`, then from `decks/pipeline/`, `python run.py <langs>` (the workflow sets `CLOZE_DATA`, `CLOZE_OUT` and `CLOZE_YUE_FREQ`); normally run through the "Build decks" workflow, not locally.

## Output rules

- Status replies: 3 to 5 bullets, no next-steps recap unless asked.
- Never paste full logs; write them to a file and show only the error lines.
- One task per thread; close it once its PR merges. Start a fresh thread after about 20 turns.
- Collect 5 to 8 visual tweaks, each with exact values (px, hex, ms), into one list for one thread.
- Prototype animations in a standalone HTML playground before touching the repo.
- QC one pilot deck before batch-building.

## Repo layout

- Deck-building code and its data live under `decks/`. Keep other parts of the project (e.g. `website/`) in their own top-level folders.

## Decks

- Every deck uses the single note type in `decks/pipeline/common.py` and the styles in `decks/pipeline/brand.py`. Do not create per-language note types or styles; add a script template in `brand.TEMPLATES` instead.
- Naming: decks "Cloze Enough: <Language> - <Product>", files "Cloze Enough - <Language> - <Product>.apkg", subdecks "Tier N - Words a-b" (500 words each, by frequency) plus "00 About and credits". Use ":" and "-", never "·".
- Licences: only CC0, public domain, CC BY, CC BY-SA. Skip NC, ND and unlicensed material (see `free_licence` in `decks/scripts/fetch_data.py`). Every new source gets a row in the tracker's Data sources tab and a line in the deck credits.
- No scraping of Google Translate or other services whose terms forbid reuse.
- After each change, add a dated line to the tracker's Update log tab and update the language's Status.
- The tracker's Summary tab (Ethan's quick view) links each deck and review sample from Languages columns AK and AL. After a final build lands in Drive, put the new `out/<code>/` file links there, since each publish changes the file IDs.
- A deck is never marked Ready until a native speaker has reviewed `native_review_sample.csv`.

## Public repo and builds

- Never commit downloaded data or built decks to main (see .gitignore). The workflow publishes each build to Ethan's Google Drive, folder "Cloze Enough/Deck builds" (`out/<code>/`, `out_noaudio/<code>/`), which Claude reads with the Google Drive connector.
- This repo is public (since 15 Dec 2026, for free Actions minutes). Never commit or upload paid content (built `.apkg` decks, full word lists, audio) or secrets to it, including branches, PRs, releases and Actions artifacts. Builds go to Google Drive (`decks/scripts/publish_build.sh` posts to the Apps Script web app in `decks/scripts/drive_upload.gs`, secrets `DRIVE_UPLOAD_URL` and `DRIVE_UPLOAD_KEY`), never to a branch here. The `builds` branch still exists on the remote (its last contents are also backed up in the project files under `decks/builds-backup/`); it must never receive builds, and don't delete it: that's Ethan's call. Its older commits may hold built decks.

## Website

- Website: everything lives in `website/`; its own rules are in `website/CLAUDE.md`. Each deck has an entry in `website/catalog.json` whose `file` must equal `brand.file_name(language, product)`, which a test checks. A deck gets a `stripe_price_id` (and goes on sale) only once it is Ready. When adding or renaming a deck product, update its catalog entry too.

## Working alongside other Claude chats

Separate chats work on this repo at the same time (one on `decks/`, one on `website/`).
- Stay in your own folder. Changes to shared files (this file, `README.md`, `.github/`) are small, one-line additions, never rewrites or reorderings of other lines.
- Before editing, fetch the latest `main`. Commit and push small changes often rather than one large change at the end.
- Never force-push or rebase `main` or another chat's branch. Bring `main` into your branch with a merge, not a rebase.
- If a merge conflict touches another chat's lines, keep both sides and ask the user if they truly contradict.
- Merging: Ethan has authorised Claude to merge its own pull requests without asking, whenever Claude believes the change furthers the project, once CI passes and there are no merge conflicts (Ethan, 15 Dec 2026).
