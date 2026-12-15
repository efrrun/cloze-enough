"""Settings, read from environment variables (or a .env file in development)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _req(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


STRIPE_SECRET_KEY = _req("STRIPE_SECRET_KEY")
STRIPE_WEBHOOK_SECRET = _req("STRIPE_WEBHOOK_SECRET")

# Public URL of the site, used to build success/cancel/download links.
SITE_URL = os.getenv("SITE_URL", "http://localhost:8000").rstrip("/")
SITE_NAME = os.getenv("SITE_NAME", "Cloze Enough")
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "support@example.com")

# Optional: transactional email through Resend (https://resend.com).
# If unset, download emails are logged instead of sent.
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
EMAIL_FROM = os.getenv("EMAIL_FROM", f"{SITE_NAME} <orders@example.com>")

DB_PATH = Path(os.getenv("DB_PATH", BASE_DIR / "data" / "shop.db"))
FILES_DIR = Path(os.getenv("FILES_DIR", BASE_DIR / "files"))
CATALOG_PATH = Path(os.getenv("CATALOG_PATH", BASE_DIR / "catalog.json"))
# Sample cards picked from built decks by scripts/make_previews.py.
PREVIEWS_DIR = Path(os.getenv("PREVIEWS_DIR", BASE_DIR / "previews"))

# Shown on the refund, terms and privacy pages.
REFUND_DAYS = int(os.getenv("REFUND_DAYS", "30"))
BUSINESS_LOCATION = os.getenv("BUSINESS_LOCATION", "British Columbia, Canada")

# Orders page at /admin, behind HTTP Basic auth (any username). Left unset, or
# shorter than 12 characters, the page is switched off and returns 404.
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

DOWNLOAD_LINK_DAYS = int(os.getenv("DOWNLOAD_LINK_DAYS", "30"))
MAX_DOWNLOADS = int(os.getenv("MAX_DOWNLOADS", "10"))
