"""Cloze Enough: storefront for Cloze Enough Anki decks.

Payments run through Stripe Checkout with Managed Payments enabled, so Stripe
is the merchant of record and handles sales tax / VAT / GST.
"""
import logging
import re
import secrets
from collections import defaultdict
from datetime import timedelta

import jinja2
import stripe
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.exception_handlers import http_exception_handler
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException
from markupsafe import Markup, escape

from . import account_routes, accounts, catalog, config, db, emailer, google_auth, net, storage
from .catalog import CATALOG, by_price_id

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("clozeenough")

try:  # On Cloudflare Workers, templates are bundled into a module (no file system).
    from . import _bundle

    ON_WORKERS = True
    _loader = jinja2.DictLoader(_bundle.TEMPLATES)
except ImportError:
    ON_WORKERS = False
    _loader = jinja2.FileSystemLoader(config.BASE_DIR / "templates")

app = FastAPI(title="Cloze Enough", docs_url=None, redoc_url=None, openapi_url=None)
templates = Jinja2Templates(env=jinja2.Environment(loader=_loader, autoescape=True))
app.include_router(account_routes.router)
app.include_router(google_auth.router)


def configure() -> None:
    """Apply settings from app.config. Runs at import, and again on Workers once the
    Worker has passed in its vars and secrets."""
    stripe.api_key = config.STRIPE_SECRET_KEY
    catalog.refresh()
    # Sends through httpx locally and through fetch() on Workers (no sockets there).
    stripe.default_http_client = net.StripeFetchClient()
    templates.env.globals.update(
        site_name=config.SITE_NAME,
        support_email=config.SUPPORT_EMAIL,
        site_url=config.SITE_URL,
        business_location=config.BUSINESS_LOCATION,
        can_email=bool(config.RESEND_API_KEY),
        public_views=accounts.VIEWS,
        policies_updated="17 December 2026",
        pile_words=catalog.pile_words,
    )


configure()

if not ON_WORKERS:
    # Locally and in Docker: SQLite, the files/ folder, and static files served by
    # the app. On Workers, the entry point sets D1 and KV, and Cloudflare serves /static.
    from fastapi.staticfiles import StaticFiles

    db.init_db()
    app.mount("/static", StaticFiles(directory=config.BASE_DIR / "static"), name="static")


ERROR_PAGES = {
    404: ("Page not found", "There's nothing at this address. It may have moved, or the link may be mistyped."),
    409: ("This deck isn't on sale yet", "It's still being reviewed by a native speaker. You can preview it on its page."),
    400: ("Something's missing", "Please go back, tick the box to confirm immediate delivery, and try again."),
    503: ("Checkout isn't open yet", "Payments aren't switched on yet. Please try again later."),
}


@app.exception_handler(StarletteHTTPException)
async def html_errors(request: Request, exc: StarletteHTTPException):
    """Browsers get a page in the site's own layout instead of raw JSON. Webhooks, the admin
    login prompt and non-HTML clients keep FastAPI's plain response."""
    wants_html = "text/html" in request.headers.get("accept", "")
    if exc.status_code == 401 or request.url.path.startswith("/webhooks") or not wants_html:
        return await http_exception_handler(request, exc)
    heading, message = ERROR_PAGES.get(exc.status_code, ("Something went wrong", "Please try again in a moment."))
    if exc.status_code == 400 and isinstance(exc.detail, str) and exc.detail != "Bad Request":
        message = exc.detail
    return templates.TemplateResponse(request, "error.html", {"heading": heading, "message": message},
                                      status_code=exc.status_code, headers=getattr(exc, "headers", None))


def tatoeba_links(credit: str) -> Markup:
    """Turn "Tatoeba #123 (name)" credits into links to the sentence pages."""
    return Markup(re.sub(
        r"#(\d+)",
        lambda m: f'<a href="https://tatoeba.org/en/sentences/show/{m[1]}">#{m[1]}</a>',
        str(escape(credit)),
    ))


templates.env.filters["tatoeba_links"] = tatoeba_links


@app.middleware("http")
async def load_user(request: Request, call_next):
    """Look up the signed-in user once per request, for the nav and the account pages.
    Requests without a session cookie (most visitors) cost no database read."""
    request.state.user = request.state.owner = request.state.view = None
    if request.cookies.get("ce_session") and not request.url.path.startswith(("/static", "/webhooks")):
        user = await accounts.user_for_token(request.cookies["ce_session"])
        if user and accounts.is_owner_account(user):
            request.state.owner = user
        # Owners in public view see the site as a visitor or a buyer (see accounts.apply_view).
        # Owner pages (/owner/...) always see the real account, so the view can be changed back.
        if not request.url.path.startswith("/owner/"):
            user, request.state.view = accounts.apply_view(user, request.cookies.get(accounts.VIEW_COOKIE))
        request.state.user = user
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    # Success and download URLs act as bearer tokens; don't leak them via Referer.
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith(("/success", "/download", "/account", "/api", "/auth", "/study", "/owner")):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


# ---------- Pages ----------

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(
        request, "index.html",
        {"products": [p for p in CATALOG.values() if not p.hidden], "daily": catalog.daily_card(),
         "meanings": catalog.SAMPLE_MEANINGS}
    )


@app.get("/decks/{slug}", response_class=HTMLResponse)
async def product_page(request: Request, slug: str):
    product = CATALOG.get(slug)
    if product is None:
        raise HTTPException(404)
    response = templates.TemplateResponse(request, "product.html", {"product": product})
    if product.hidden:
        response.headers["X-Robots-Tag"] = "noindex"
    return response


@app.get("/decks/{slug}/credits", response_class=HTMLResponse)
async def deck_credits(request: Request, slug: str):
    """Just the sources table, for the study page to swap in when the deck changes."""
    product = CATALOG.get(slug)
    if product is None or not product.credits:
        raise HTTPException(404)
    return templates.TemplateResponse(request, "_credits.html", {"p": product},
                                      headers={"X-Robots-Tag": "noindex"})


@app.get("/about", response_class=HTMLResponse)
async def about(request: Request):
    return templates.TemplateResponse(request, "about.html", {})


@app.get("/terms", response_class=HTMLResponse)
async def terms(request: Request):
    return templates.TemplateResponse(request, "terms.html", {})


@app.get("/privacy", response_class=HTMLResponse)
async def privacy(request: Request):
    return templates.TemplateResponse(request, "privacy.html", {})


@app.get("/refunds", response_class=HTMLResponse)
async def refunds(request: Request):
    return templates.TemplateResponse(request, "refunds.html", {})


@app.get("/cancel", response_class=HTMLResponse)
async def cancel(request: Request):
    return templates.TemplateResponse(request, "cancel.html", {})


# ---------- For search engines ----------

# Pages search engines should index. Checkout, success, download and resend
# pages are private or one-off, so they're left out and disallowed.
PUBLIC_PATHS = ["/", "/about", "/terms", "/privacy", "/refunds"]


@app.get("/robots.txt", response_class=PlainTextResponse)
async def robots():
    return (
        "User-agent: *\n"
        "Disallow: /checkout\nDisallow: /success\nDisallow: /download/\n"
        "Disallow: /resend\nDisallow: /cancel\nDisallow: /webhooks/\nDisallow: /admin\nDisallow: /owner/\n"
        f"Sitemap: {config.SITE_URL}/sitemap.xml\n"
    )


@app.get("/sitemap.xml")
async def sitemap():
    routes = {getattr(r, "path", None) for r in app.routes}
    paths = [p for p in PUBLIC_PATHS if p in routes] + [
        f"/decks/{p.slug}" for p in CATALOG.values() if not p.hidden]
    urls = "".join(f"<url><loc>{escape(config.SITE_URL + p)}</loc></url>" for p in paths)
    body = ('<?xml version="1.0" encoding="UTF-8"?>'
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>')
    return Response(body, media_type="application/xml")


@app.get("/healthz")
async def healthz():
    return {"ok": True}


# ---------- Checkout ----------

@app.post("/checkout")
async def create_checkout_session(request: Request, slug: str = Form(...), consent: str = Form("")):
    product = CATALOG.get(slug)
    if product is None:
        raise HTTPException(404)
    if not product.available:
        raise HTTPException(409, "This deck isn't on sale yet.")
    if consent != "yes":
        # Buyers must ask for immediate delivery and accept that they can't cancel once it's
        # delivered (the EU and UK withdrawal waiver for digital content).
        raise HTTPException(400, "Please tick the box to confirm immediate delivery.")
    if not config.STRIPE_SECRET_KEY:
        raise HTTPException(503, "Checkout isn't switched on yet.")
    # Signed in: the order goes straight into this account (see fulfill_checkout).
    user = getattr(request.state, "user", None)
    extra = {"client_reference_id": str(user["id"])} if user else {}
    session = await stripe.checkout.Session.create_async(
        **extra,
        ui_mode="hosted_page",
        mode="payment",
        line_items=[{"price": product.stripe_price_id, "quantity": 1}],
        managed_payments={"enabled": True},  # Stripe acts as merchant of record
        metadata={"slug": product.slug},
        success_url=f"{config.SITE_URL}/success?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{config.SITE_URL}/cancel",
    )
    return RedirectResponse(session.url, status_code=303)


async def fulfill_checkout(session_id: str):
    """Create the order and email the link. Idempotent: safe to call repeatedly.

    Called from both the webhook (the reliable path) and the success page
    (so the buyer sees their link immediately even if the webhook is slow).
    Returns the order row, or None if the session isn't paid yet.
    """
    session = await stripe.checkout.Session.retrieve_async(session_id, expand=["line_items"])
    if session.payment_status not in ("paid", "no_payment_required"):
        return None

    # The price actually charged (from Stripe) decides what the buyer gets.
    # Metadata is only a cross-check: if they disagree, refuse to fulfil.
    items = session.line_items.data if session.line_items else []
    product = by_price_id(items[0].price.id) if len(items) == 1 else None
    metadata = session.metadata.to_dict() if session.metadata else {}
    if product is None or metadata.get("slug") not in (None, product.slug):
        log.error("Session %s doesn't match the catalog; not fulfilling", session_id)
        return None
    slug = product.slug

    email = session.customer_details.email if session.customer_details else None
    order, created = await db.create_order_if_new(
        session_id=session.id,
        product_slug=slug,
        email=email,
        amount_total=session.amount_total,
        currency=session.currency,
    )
    if created:
        log.info("New order %s for %s (%s)", order["id"], slug, email)
    if order["user_id"] is None:
        await accounts.attach_order(order["id"], getattr(session, "client_reference_id", None), email)
    if email and not order["email_sent"]:
        url = f"{config.SITE_URL}/download/{order['download_token']}"
        if await emailer.send_download_email(email, CATALOG[slug].name, url):
            await db.mark_email_sent(order["id"])
            order = await db.get_order_by_session(session.id)
    return order


@app.get("/success", response_class=HTMLResponse)
async def success(request: Request, session_id: str):
    try:
        order = await db.get_order_by_session(session_id) or await fulfill_checkout(session_id)
    except stripe.InvalidRequestError:
        raise HTTPException(404)
    product = CATALOG.get(order["product_slug"]) if order else None
    # Signed in: file a guest order in this account (the session ID proves the purchase).
    in_account = bool(order and request.state.user
                      and await accounts.claim_order(order["id"], request.state.user["id"]))
    return templates.TemplateResponse(
        request,
        "success.html",
        {
            "order": order,
            "product": product,
            "in_account": in_account,
            "download_url": f"/download/{order['download_token']}" if order else None,
            "signin_next": f"/success?session_id={session_id}",
        },
    )


@app.post("/webhooks/stripe")
async def stripe_webhook(request: Request):
    if not config.STRIPE_WEBHOOK_SECRET:
        raise HTTPException(503, "Webhooks aren't set up yet.")
    payload = await request.body()
    sig = request.headers.get("stripe-signature")
    try:
        event = stripe.Webhook.construct_event(payload, sig, config.STRIPE_WEBHOOK_SECRET)
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(400, "Invalid signature")

    if event["type"] in (
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    ):
        # Always re-fetch the session from Stripe rather than trusting the event
        # payload, so a stale or duplicate event can't fulfil the wrong state.
        # Any exception here returns a 500, and Stripe retries the event later.
        await fulfill_checkout(event["data"]["object"]["id"])
    elif event["type"] == "checkout.session.async_payment_failed":
        # Delayed payment (e.g. bank debit) failed: no order was created, so
        # there's nothing to revoke. Stripe emails the buyer as merchant of record.
        log.warning("Async payment failed for session %s", event["data"]["object"]["id"])
    return {"received": True}


# ---------- Lost links ----------

RESEND_COOLDOWN = timedelta(minutes=10)


@app.get("/resend", response_class=HTMLResponse)
async def resend_form(request: Request):
    return templates.TemplateResponse(
        request, "resend.html", {"sent": False, "can_email": bool(config.RESEND_API_KEY)}
    )


@app.post("/resend", response_class=HTMLResponse)
async def resend_links(request: Request, email: str = Form(..., max_length=254)):
    """Email fresh download links for every order placed with this address.

    The page looks the same whether or not the address has orders, so it can't be
    used to find out who bought what. Links only go to the address used at checkout.
    """
    can_email = bool(config.RESEND_API_KEY)
    orders = [o for o in await db.orders_for_email(email) if o["product_slug"] in CATALOG] if can_email else []
    if orders and not db.recently_resent(orders, RESEND_COOLDOWN):
        new_links = {o["id"]: db.new_link_values() for o in orders}
        links = [
            (CATALOG[o["product_slug"]].name, f"{config.SITE_URL}/download/{new_links[o['id']][0]}")
            for o in orders
        ]
        # Only swap the links in once the email has gone out, so a failed send
        # never leaves the buyer with a dead link and no new one.
        if await emailer.send_relink_email(orders[0]["email"], links):
            await db.replace_links(new_links)
            log.info("Resent %d download link(s)", len(orders))
    return templates.TemplateResponse(
        request, "resend.html", {"sent": True, "can_email": can_email}
    )


# ---------- Admin ----------

basic_auth = HTTPBasic(auto_error=False)


async def require_admin(creds: HTTPBasicCredentials | None = Depends(basic_auth)):
    if len(config.ADMIN_PASSWORD) < 12:
        raise HTTPException(404)  # switched off: look like any missing page
    if creds is None or not secrets.compare_digest(
        creds.password.encode(), config.ADMIN_PASSWORD.encode()
    ):
        raise HTTPException(401, headers={"WWW-Authenticate": 'Basic realm="orders"'})


@app.get("/admin", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
async def admin(request: Request):
    orders = await db.all_orders()
    totals = defaultdict(lambda: {"count": 0, "amounts": defaultdict(int)})
    for o in orders:
        t = totals[o["product_slug"]]
        t["count"] += 1
        t["amounts"][(o["currency"] or "").upper()] += o["amount_total"] or 0
    response = templates.TemplateResponse(
        request, "admin.html",
        {"orders": orders, "totals": dict(totals), "catalog": CATALOG, "site_url": config.SITE_URL},
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    return response


# ---------- Downloads ----------

@app.get("/download/{token}")
async def download(request: Request, token: str):
    result = await db.claim_download(token)
    if isinstance(result, str):
        return templates.TemplateResponse(
            request, "download_error.html", {"reason": result}, status_code=404
        )
    if request.state.user and result["user_id"] is None:
        # Opened while signed in: the deck joins this account's Your decks.
        await accounts.claim_order(result["id"], request.state.user["id"])
    product = CATALOG[result["product_slug"]]
    data = await storage.files.get(product.file)
    if data is None:
        log.error("Missing file for %s: %s", product.slug, product.file)
        raise HTTPException(500, "File unavailable; please contact support.")
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{product.file}"'},
    )
