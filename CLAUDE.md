# Notes for Claude

- Deck-building code and its data live under `decks/`. Keep other parts of the project (e.g. `website/`) in their own top-level folders.

- Every deck uses the single note type in `decks/pipeline/common.py` and the styles in `decks/pipeline/brand.py`. Do not create per-language note types or styles; add a script template in `brand.TEMPLATES` instead.
- Naming: decks "Cloze Enough: <Language> - <Product>", files "Cloze Enough - <Language> - <Product>.apkg", subdecks "Tier N - Words a-b" (500 words each, by frequency) plus "00 About and credits". Use ":" and "-", never "·".
- Licences: only CC0, public domain, CC BY, CC BY-SA. Skip NC, ND and unlicensed material (see `free_licence` in `decks/scripts/fetch_data.py`). Every new source gets a row in the tracker's Data sources tab and a line in the deck credits.
- No scraping of Google Translate or other services whose terms forbid reuse.
- After each change, add a dated line to the tracker's Update log tab and update the language's Status.
- The tracker's Summary tab (Ethan's quick view) links each deck and review sample from Languages columns AK and AL. After a final build lands in Drive, put the new `out/<code>/` file links there, since each publish changes the file IDs.
- A deck is never marked Ready until a native speaker has reviewed `native_review_sample.csv`.
- Never commit downloaded data or built decks to main (see .gitignore). The workflow publishes each build to Ethan's Google Drive, folder "Cloze Enough/Deck builds" (`out/<code>/`, `out_noaudio/<code>/`), which Claude reads with the Google Drive connector.
- This repo is public (since 15 Dec 2026, for free Actions minutes). Never commit or upload paid content (built `.apkg` decks, full word lists, audio) or secrets to it, including branches, PRs, releases and Actions artifacts. Builds go to Google Drive (`decks/scripts/publish_build.sh` posts to the Apps Script web app in `decks/scripts/drive_upload.gs`, secrets `DRIVE_UPLOAD_URL` and `DRIVE_UPLOAD_KEY`), never to a branch here. The old `builds` branch was deleted; its last contents are backed up in the project files under `decks/builds-backup/`.
- Website: everything lives in `website/`; its own rules are in `website/CLAUDE.md`. Each deck has an entry in `website/catalog.json` whose `file` must equal `brand.file_name(language, product)`, which a test checks. A deck gets a `stripe_price_id` (and goes on sale) only once it is Ready. When adding or renaming a deck product, update its catalog entry too.

## Working alongside other Claude chats

Separate chats work on this repo at the same time (one on `decks/`, one on `website/`).
- Stay in your own folder. Changes to shared files (this file, `README.md`, `.github/`) are small, one-line additions, never rewrites or reorderings of other lines.
- Before editing, fetch the latest `main`. Commit and push small changes often rather than one large change at the end.
- Never force-push or rebase `main` or another chat's branch. Bring `main` into your branch with a merge, not a rebase.
- If a merge conflict touches another chat's lines, keep both sides and ask the user if they truly contradict.
- Merging: Ethan has authorised Claude to merge its own pull requests without asking, whenever Claude believes the change furthers the project, once CI passes and there are no merge conflicts (Ethan, 15 Dec 2026).
