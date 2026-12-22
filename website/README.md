# Cloze Enough website

The storefront for Cloze Enough decks, built with FastAPI. Run every command below from this
`website/` folder. The site uses its own ivory mahjong look (jade felt band, ivory tiles for
Chinese script, red for prices and Buy). Tokens sit at the top of `static/style.css`, and the
fonts are self-hosted in `static/fonts/`.

- **Payments:** Stripe Checkout with **Managed Payments** enabled. Stripe is the
  merchant of record, so it calculates, collects and remits sales tax / VAT / GST.
- **Fulfilment:** a signed Stripe webhook creates the order (idempotently, since webhooks
  can be delivered more than once), files it in the buyer's Google account and emails a download link.
- **Downloads:** files stay private on the server. Buyers download from Your decks while signed in
  with Google; each order also has a random link token that doesn't expire and has no download cap.
  Owners check a buyer's purchases and access at `/owner/customers`.
- **Hosting:** Docker Compose plus Cloudflare Tunnel, so the site is public without opening
  router ports or exposing your home IP.

```
app/
  main.py      routes: pages, /checkout, /webhooks/stripe, /success, /download/{token}
  db.py        SQLite orders table, idempotent order creation, download claims
  catalog.py   loads catalog.json (your products)
  emailer.py   download emails via Resend (logs instead if no API key)
  net.py       outgoing HTTP for Stripe and Resend: httpx locally, fetch() on Workers (no sockets there)
  config.py    settings from environment / .env
templates/     Jinja2 HTML pages
static/        CSS and screenshots
files/         your .apkg files (private; not committed)
tests/         pytest suite (Stripe calls are mocked)
```

---

## 1. Run it locally

Use Python 3.12 or newer (works on Windows, macOS or Linux).

```bash
cd website
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
pytest                      # should report 19 passed
cp .env.example .env        # Windows: copy .env.example .env
```

## 2. Set up Stripe (test mode first)

1. Create a Stripe account and stay in **test mode** (toggle in the Dashboard).
2. Activate **Managed Payments** under Settings → Managed Payments. Stripe reviews
   eligibility, so do this early.
3. Under **Product catalog**, create one product per deck. Choose a **tax code labelled
   "Eligible for Managed Payments"**. The sandbox test product uses
   `txcd_10503000` ("Digital other news or documents - downloadable - non subscription -
   with permanent rights"), the closest fit for a downloadable flashcard file.
   Copy the resulting **Price ID** (`price_...`).
4. Put your secret key (`sk_test_...`) in `.env` as `STRIPE_SECRET_KEY`.

## 3. Add your decks

1. Build a deck with the pipeline in `decks/` (the GitHub Actions "Build decks" workflow),
   and download the .apkg file from the workflow run's artifacts.
2. Put the .apkg file in `website/files/`, keeping the pipeline's file name
   (e.g. `Cloze Enough - Tagalog - Core 2000.apkg`).
3. In `catalog.json`, each deck already has an entry. A deck without a Stripe price shows as
   **Coming soon** and can't be bought. When a deck is marked Ready in the tracker (after
   native review), set `"ready": true` and `"price_cents"` (CAD, e.g. `1500`) in its entry.
   Don't type price IDs into `catalog.json`: with a **live** `STRIPE_SECRET_KEY`, each deploy
   runs `scripts/stripe_prices.py`, which finds or creates the product (`cloze-enough-<slug>`,
   tax code `txcd_10503000`) and a price (lookup key `cloze-enough:<slug>:<cents>:cad`), and
   bundles a copy of the catalog with `stripe_price_id` and `price_display` filled in. Changing
   `price_cents` makes a new price on the next deploy. With a test key, ready decks stay Coming
   soon on the public site; for a local test purchase run
   `STRIPE_SECRET_KEY=sk_test_... python scripts/stripe_prices.py catalog.local.json --allow-test`. A new deck also
   needs `sample_words`: one list per set in `SAMPLE_MEANINGS` (`app/catalog.py`), each with
   the deck's own words for those five meanings in that order, taken from the deck's word list.
4. Refresh the deck page's sample cards from the reviewed build:
   `python scripts/make_previews.py "path/to/Cloze Enough - Tagalog - Core 2000.apkg" tagalog-core-2000`.
   It writes `previews/<slug>.json`, picking 8 cards spread across the frequency range and
   printing them so you can check them. Use `--ranks 276,234,...` to choose cards by hand (the
   first one becomes the tap-to-reveal card). A deck without a previews file falls back to
   `sample_sentence` in `catalog.json`.
   Then take the "In the Anki app" pictures from the same build with `scripts/anki_shots.py` (Linux, runs the
   real Anki desktop app; setup is at the top of the script). It writes three pictures to `static/shots/`; list
   them in the deck's `screenshots` in `catalog.json` as question, answer, deck list. Retake them whenever the
   sample cards or the card design change.
   The same file's "sample" (those cards plus more, 10 in all) is the free sample anyone can try
   on the study page; without it the study page samples the 8 deck-page cards. To add it without
   changing the deck page, pass the current cards back with `--ranks`.
   The home page's felt shows a daily puzzle instead: one Cantonese, Japanese or Korean
   sentence a day, eight characters on eight tiles, rotating through `previews/daily.json`
   (the day turns over at midnight Pacific; the server picks it, so the page stays static).
   After those decks are rebuilt, refresh it with `python scripts/make_daily.py` (see its
   docstring for the ranks in use). It also re-cuts the tiny Japanese and Korean tile fonts.
5. Write the deck's sources table from the same build's credits file:
   `python scripts/make_credits.py path/to/CREDITS_AND_LICENCE.txt tagalog-core-2000`.
   It writes `credits/<slug>.json`, which the deck page and study page show as "Sources and
   credits". Every deck in `catalog.json` needs one (a test checks). Run it again after a rebuild.
6. Once the site has a public address, set `STORE_URL` in `decks/pipeline/brand.py` and
   rebuild the decks, so each deck's About card links back to the store.

## 4. Test a purchase end to end

Install the [Stripe CLI](https://docs.stripe.com/stripe-cli), then in two terminals:

```bash
stripe listen --forward-to localhost:8000/webhooks/stripe   # prints whsec_... -> put in .env
uvicorn app.main:app --reload
```

Every deck in `catalog.json` is "Coming soon" until it passes native review, so for a test
purchase use a local copy of the catalog that git ignores:

```bash
cp catalog.json catalog.local.json    # Windows: copy catalog.json catalog.local.json
```

In `catalog.local.json`, give one deck a test `stripe_price_id` and a `price_display`, put a
test .apkg with that deck's file name in `files/`, and add `CATALOG_PATH=catalog.local.json`
to `.env`. Never copy test price IDs into `catalog.json` itself.

Open http://localhost:8000, buy a deck with test card `4242 4242 4242 4242`, any future
expiry date and any CVC, and download it from the success page. Try a few billing countries
to see how the tax changes.

## 5. Go live for free on Cloudflare Workers (current setup)

The site runs as a Python Cloudflare Worker: free, always on, no home PC needed. Orders are
stored in Cloudflare D1 and deck files in Workers KV, both on the free plan without a card.
The address is `https://cloze-enough.<your-subdomain>.workers.dev`.

**One-time setup (you):**

1. Create a free Cloudflare account and pick a workers.dev subdomain under *Workers & Pages*.
2. Create an API token from the **Edit Cloudflare Workers** template, adding *Account → D1 → Edit*.
3. In GitHub → Settings → Secrets and variables → Actions, add the secrets
   `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`. Optional *variables*: `SUPPORT_EMAIL`
   (shown on the site), `EMAIL_FROM`, and `SITE_URL` if you later use your own domain.

**Every push to `main` that touches `website/`** then runs the *Website on Cloudflare*
workflow: it runs the Worker locally and checks every page, finds or creates the D1 database,
KV namespace and workers.dev subdomain, applies `migrations/`, deploys, and checks the live site.
When `STRIPE_SECRET_KEY` is set it also creates the Stripe webhook endpoint for
`SITE_URL/webhooks/stripe` (`scripts/stripe_webhook.py`) and stores its signing secret on the
Worker, so `STRIPE_WEBHOOK_SECRET` only needs setting by hand if you want to override it. It
then starts a real sandbox checkout for the hidden test product and fails the deploy, printing
the Worker log, if checkout doesn't reach Stripe. With a live key it first creates the Stripe
prices for ready decks (`scripts/stripe_prices.py`, see section 3) and checks checkout on the
first deck on sale instead.

**Test purchase:** with a test key (`sk_test_...`), `/decks/test-purchase` sells a hidden CA$1
product (`TEST_PRICE_ID`, defaulting to the sandbox price in the workflow) whose download is a
small text file. It's left off the home page and sitemap, marked noindex, and switches itself
off with a live key. Pay with card 4242 4242 4242 4242.

**Secrets** (`STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `RESEND_API_KEY`, `ADMIN_PASSWORD`):
add them as GitHub Actions secrets and the next deploy copies them to the Worker. Until the
Stripe keys exist, checkout is switched off and the site works as a catalogue.

**Deck files:** upload a Ready deck to KV with
`npx wrangler kv key put --binding DECKS "Cloze Enough - Tagalog - Core 2000.apkg" --path <file> --remote`
from `build/worker` (after `python scripts/build_worker.py --kv-id <id>`).

**Try the Worker locally:** `python scripts/build_worker.py`, then in `build/worker`:
`uv sync`, `uv run pywrangler d1 migrations apply DB --local`, `uv run pywrangler dev`.

## 6. Or host it yourself with Docker

**Recommended:** install Ubuntu Server (simplest to keep running unattended). On Windows,
Docker Desktop with WSL2 also works, but you have to set Windows to never sleep and to
start Docker on login.

1. Install Docker and Docker Compose.
2. Buy a domain and add it to a free Cloudflare account.
3. In Cloudflare Zero Trust → Networks → Tunnels, create a tunnel. Add a public hostname
   (e.g. `clozeenough.com`) pointing to service `http://shop:8000`. Copy the tunnel
   token into `.env` as `CLOUDFLARE_TUNNEL_TOKEN`.
4. Set `SITE_URL=https://clozeenough.com` in `.env`.
5. In Stripe, switch to live mode. Create live products and prices, then update
   `catalog.json` and `STRIPE_SECRET_KEY`. Under Developers → Webhooks, add the endpoint
   `https://clozeenough.com/webhooks/stripe` with the events
   `checkout.session.completed` and `checkout.session.async_payment_succeeded`.
   Copy its signing secret into `STRIPE_WEBHOOK_SECRET`.
6. Optional: create a Resend account, verify your domain and set `RESEND_API_KEY` and
   `EMAIL_FROM`, so buyers get the download link by email.
7. Start the site: `docker compose up -d --build`.
8. Point a free uptime monitor (e.g. UptimeRobot) at `https://clozeenough.com/healthz`
   so you're emailed if the site goes down.
9. Back up `data/shop.db` regularly (it holds your orders and download tokens).

## Accounts and online study

Buyers can sign in (Google), see their decks at `/account`, download them again at any time, and study them
online at `/study` with FSRS scheduling (`app/study.py`, the `fsrs` package). Progress is stored in D1
(`migrations/0002_accounts_study.sql`).

**The study page** (`/study`, or `/study/<deck>` to open one deck) lists every deck the user owns beside the
card, with today's due and new counts, and switches between them without leaving the page. It reads each deck
straight from its .apkg in the browser (`static/apkg.js`, no libraries: a small zip reader and a read-only
SQLite reader for Anki's `collection.anki2`). The file downloads once per device and deck version from
`/api/study/<deck>/deck.apkg` and is kept in the browser's Cache Storage; audio is sliced out of it as it plays
(the word's recording, then the sentence's, as on the back of the Anki card). The server only schedules.
`tests/test_apkg_js.py` runs the reader under Node on a made-up deck.

**Switching on Google sign-in** (free, about 10 minutes):

1. Go to [Google Cloud console](https://console.cloud.google.com/) and create a project called Cloze Enough.
2. Open **Google Auth Platform**. Under Branding, set the app name "Cloze Enough" and the support email. Under
   Audience, choose External, then **Publish app** (basic sign-in needs no Google review; while it says
   "Testing", only listed test users can sign in).
3. Under Clients, create a client of type **Web application** with
   - Authorized JavaScript origin: `https://cloze-enough.clozeenough.workers.dev`
   - Authorized redirect URI: `https://cloze-enough.clozeenough.workers.dev/auth/google/callback`
4. In GitHub (repo Settings, Secrets and variables, Actions), add the secrets `GOOGLE_CLIENT_ID`,
   `GOOGLE_CLIENT_SECRET`, and `OWNER_EMAILS` (your own Google address, or several separated by commas or line breaks; owners can study and download every deck,
   including ones not on sale). Keep `OWNER_EMAILS` a secret, not a variable: Actions logs are public.
5. Re-run the latest "Website on Cloudflare" workflow (or merge anything into `main`). `/signin` then shows
   "Continue with Google".

If the site moves to its own domain, add the new origin and redirect URI to the client and set `SITE_URL`.

**Public view (owners).** On Your decks, owners can switch to "Signed out" or "Signed in with decks" to see
the site as customers do; a bar at the top switches between them or exits.

**Putting a deck online.** Each deck needs its .apkg and a small `study/<slug>/ids.json` in KV. The "Build decks" workflow does this by
itself after every full build (for every deck with a catalog entry), using the Cloudflare secrets the deploy
already has. To do it by hand with a built deck from Google Drive:

```
set CLOUDFLARE_API_TOKEN=...      (a Cloudflare API token with "Workers KV Storage: Edit")
set CLOUDFLARE_ACCOUNT_ID=...
python scripts/make_study.py "Cloze Enough - Cantonese - Spoken 2000.apkg" cantonese-spoken-2000 --upload
```

This uploads the .apkg (what the study page and downloads serve), then `study/<slug>/ids.json` (card ids in
study order, the .apkg's version hash and size). Run it again after every rebuild; browsers fetch the new
version by themselves. Never commit `build/study`: it is paid content. (Before 16 Dec 2026 it also made
`cards.json` and `audio-<n>.bin`; nothing reads those now, and old copies left in KV are harmless.)

**Trying it locally.** `DEV_LOGIN=1 OWNER_EMAILS=you@example.com uvicorn app.main:app`, then sign in at
`/signin` with that email (the local test form; it never exists on Workers). Owner emails see every deck. Put
the .apkg in `files/` and its `ids.json` in `files/study/<slug>/` (`make_study.py` writes it to `build/study/`).

## Lost download links

Buyers can get fresh links at `/resend` by entering their checkout email. It needs Resend set
up (section 5, step 6); without it the page just points them to your support email. New links
replace the old ones, reset the download count, and can be requested once every 10 minutes.
The page looks the same whether or not the address has bought anything.

## Orders page

Set `ADMIN_PASSWORD` in `.env` (at least 12 characters) and open `/admin`. Your browser asks
for a username and password: any username works. The page lists every order with its email,
amount, download count and link, plus totals per deck. It's read-only.

## Refunds

Sales are final: buyers tick a required box asking for immediate delivery and accepting that
they can't cancel once it's delivered (the EU and UK withdrawal waiver for digital content), and
`/checkout` refuses without it. Faulty decks are still fixed or refunded, and statutory rights
are kept. Refunds you do give happen in the Stripe Dashboard. Under Managed Payments, Link
support can still refund within 60 days in some cases; turn off auto-approval in Dashboard >
Settings > Managed Payments. With no password set, `/admin` returns 404.

## Next steps / ideas

- A free sample-deck page that collects email addresses
- Deck previews rendered from the .apkg (it's a zip containing SQLite, so it's readable from Python)
