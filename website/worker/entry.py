"""Cloudflare Workers entry point for the Cloze Enough shop.

scripts/build_worker.py copies this file and app/ into build/worker/src, with the
templates, catalog and sample cards bundled into app/_bundle.py. The same FastAPI
app runs here as locally; only storage differs: orders in D1, deck files in KV.
"""
# Imported at the top so they're captured in the Worker's startup snapshot,
# keeping per-request CPU time low.
import fastapi  # noqa: F401
import fsrs  # noqa: F401
import jinja2  # noqa: F401
import stripe  # noqa: F401
from workers import WorkerEntrypoint

import asgi
from app import config, storage
from app import main as shop

# Plain-text vars and secrets the Worker passes to the app.
SETTINGS = [
    "SITE_URL", "SITE_NAME", "SUPPORT_EMAIL", "EMAIL_FROM",
    "STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "RESEND_API_KEY", "ADMIN_PASSWORD",
    "TEST_PRICE_ID", "OWNER_EMAILS", "SESSION_DAYS", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
    "BUSINESS_LOCATION", "DOWNLOAD_LINK_DAYS", "MAX_DOWNLOADS",
]

_configured = False


def _setup(env) -> None:
    global _configured
    values = {}
    for name in SETTINGS:
        try:
            value = getattr(env, name)
        except AttributeError:
            continue
        if value is not None:
            values[name] = str(value)
    config.load(values)
    shop.configure()
    storage.store = storage.D1Store(env.DB)
    storage.files = storage.KVFiles(env.DECKS)
    _configured = True


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        if not _configured:
            _setup(self.env)
        return await asgi.fetch(shop.app, request, self.env, self.ctx)
