"""Settings, read from environment variables (or a .env file in development).

On Cloudflare Workers there is no process environment: the Worker passes its
vars and secrets to load() on the first request instead.
"""
import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

try:  # python-dotenv is only installed for local and Docker runs
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass


def load(env) -> None:
    """(Re)read every setting from a mapping such as os.environ."""
    g = globals()
    get = lambda name, default="": (env.get(name) or default)  # noqa: E731

    # Stripe. Without these, the site still runs but checkout is switched off.
    g["STRIPE_SECRET_KEY"] = get("STRIPE_SECRET_KEY")
    g["STRIPE_WEBHOOK_SECRET"] = get("STRIPE_WEBHOOK_SECRET")
    # A Stripe test-mode price for the hidden /decks/test-purchase page. Ignored
    # unless STRIPE_SECRET_KEY is a test key (sk_test_...).
    g["TEST_PRICE_ID"] = get("TEST_PRICE_ID")

    # Public URL of the site, used to build success/cancel/download links.
    g["SITE_URL"] = get("SITE_URL", "http://localhost:8000").rstrip("/")
    g["SITE_NAME"] = get("SITE_NAME", "Cloze Enough")
    g["SUPPORT_EMAIL"] = get("SUPPORT_EMAIL", "clozeenough@gmail.com")

    # Optional: transactional email through Resend (https://resend.com).
    # If unset, download emails are logged instead of sent.
    g["RESEND_API_KEY"] = get("RESEND_API_KEY")
    g["EMAIL_FROM"] = get("EMAIL_FROM", f"{g['SITE_NAME']} <orders@example.com>")

    # Local and Docker storage. On Cloudflare, orders live in D1 and deck files in KV.
    g["DB_PATH"] = Path(get("DB_PATH", BASE_DIR / "data" / "shop.db"))
    g["FILES_DIR"] = Path(get("FILES_DIR", BASE_DIR / "files"))
    g["CATALOG_PATH"] = Path(get("CATALOG_PATH", BASE_DIR / "catalog.json"))
    # Sample cards picked from built decks by scripts/make_previews.py.
    g["PREVIEWS_DIR"] = Path(get("PREVIEWS_DIR", BASE_DIR / "previews"))
    # Each deck's sources, written from its build by scripts/make_credits.py.
    g["CREDITS_DIR"] = Path(get("CREDITS_DIR", BASE_DIR / "credits"))

    # Shown on the terms and privacy pages.
    g["BUSINESS_LOCATION"] = get("BUSINESS_LOCATION", "British Columbia, Canada")

    # Orders page at /admin, behind HTTP Basic auth (any username). Left unset, or
    # shorter than 12 characters, the page is switched off and returns 404.
    g["ADMIN_PASSWORD"] = get("ADMIN_PASSWORD")

    # Accounts. Sign-in sessions last this many days.
    g["SESSION_DAYS"] = int(get("SESSION_DAYS", "60"))
    # Emails that may study and download every deck, on sale or not (Ethan, for
    # checking decks), separated by commas, spaces or line breaks. Only
    # Google-verified addresses count.
    g["OWNER_EMAILS"] = {e.lower() for e in re.split(r"[\s,;]+", get("OWNER_EMAILS")) if e}
    # Google sign-in (OAuth client from Google Cloud console). Unset: sign-in is off.
    g["GOOGLE_CLIENT_ID"] = get("GOOGLE_CLIENT_ID")
    g["GOOGLE_CLIENT_SECRET"] = get("GOOGLE_CLIENT_SECRET")
    # Local runs only: /auth/dev?email=... signs in without Google. Ignored on Workers.
    g["DEV_LOGIN"] = get("DEV_LOGIN") == "1"


load(os.environ)
