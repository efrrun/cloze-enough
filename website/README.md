# Cloze Enough website

The storefront for Cloze Enough decks: FastAPI and Jinja templates, plain CSS and JavaScript with no build step,
running as a Python Cloudflare Worker with D1 and KV. Run every command below from `website/`.

## Layout

```
app/          routes, accounts, study scheduling, orders, storage
templates/    Jinja pages
static/       CSS, JavaScript, self-hosted fonts, screenshots
catalog.json  the decks on the site
previews/     sample cards per deck        credits/   sources and licences per deck
migrations/   D1 (SQLite) schema           worker/    Worker entry point
scripts/      build, deploy and content tools
tests/        pytest suite (Stripe and Google calls are mocked)
```

## Run it locally

```bash
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -q
cp .env.example .env
uvicorn app.main:app --reload
```

`DEV_LOGIN=1 OWNER_EMAILS=you@example.com uvicorn app.main:app` adds a local sign-in form at `/signin`; it never
exists on Workers. Owner accounts can open every deck. Put `.apkg` files in `files/`.

To try the Worker itself: `python scripts/build_worker.py`, then in `build/worker` run `uv sync`,
`uv run pywrangler d1 migrations apply DB --local` and `uv run pywrangler dev`.

## Payments

Stripe Checkout with Managed Payments, so Stripe is the merchant of record and handles sales tax. A signed webhook
creates each order (idempotently, keyed on the Checkout Session), files it in the buyer's account and emails a
download link. For local tests run `stripe listen --forward-to localhost:8000/webhooks/stripe` with a test key.

## Adding a deck

1. Add its entry to `catalog.json`. `file` must match the pipeline's file name, and `sample_words` has one list per
   set in `SAMPLE_MEANINGS` (`app/catalog.py`), in that order.
2. Sample cards: `python scripts/make_previews.py "<deck>.apkg" <slug>`.
3. Sources table: `python scripts/make_credits.py CREDITS_AND_LICENCE.txt <slug>`.
4. Anki pictures: `scripts/anki_shots.py` (setup is at the top of the script).
5. To sell it, set `"ready": true` and `"price_cents"`. Never type `stripe_price_id`: the deploy runs
   `scripts/stripe_prices.py`, which creates the Stripe product and price.

The home page's search finds a deck by language and product; `search_terms` in its catalog entry adds other names.
`scripts/make_daily.py` refreshes the home page's daily puzzle. The "Build decks" workflow puts each deck online for
owners; by hand, that is `python scripts/make_study.py "<deck>.apkg" <slug> --upload`. Never commit decks or
`build/study/`.

## Deployment

Every push to `main` that touches `website/` runs the Worker locally, checks every page, then deploys and checks the
live site (`.github/workflows/website-cloudflare.yml`). It uses these GitHub Actions secrets:

| Secret | For |
|---|---|
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | Deploying (Workers, D1 and KV edit access) |
| `STRIPE_SECRET_KEY` | Checkout; the webhook and its signing secret are set up by the deploy |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google sign-in; redirect URI `<site>/auth/google/callback` |
| `OWNER_EMAILS` | Accounts that can open every deck and look up customers |
| `RESEND_API_KEY` | Download emails (optional) |
| `ADMIN_PASSWORD` | The read-only orders page at `/admin` (optional, at least 12 characters) |

Optional variables: `SITE_URL`, `SUPPORT_EMAIL`, `EMAIL_FROM`.
