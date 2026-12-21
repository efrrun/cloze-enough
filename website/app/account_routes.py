"""Routes for accounts and online study.

JSON endpoints under /api are for the study page's own script. Every POST checks
that the request came from this site (Origin header), on top of the SameSite=Lax
session cookie, so other sites can't submit answers or sign people out.
"""
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse

from . import accounts, config, storage, study
from .catalog import CATALOG

try:
    from . import _bundle  # noqa: F401  (present only in the Workers build)

    ON_WORKERS = True
except ImportError:
    ON_WORKERS = False

router = APIRouter()


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        accounts.COOKIE, token,
        max_age=config.SESSION_DAYS * 86400,
        httponly=True,
        secure=config.SITE_URL.startswith("https://"),
        samesite="lax",
        path="/",
    )


async def current_user(request: Request) -> dict | None:
    if not hasattr(request.state, "user"):
        request.state.user = await accounts.user_for_token(request.cookies.get(accounts.COOKIE))
    return request.state.user


async def require_user(request: Request) -> dict:
    user = await current_user(request)
    if user is None:
        raise HTTPException(401, "Sign in first.")
    return user


def same_origin(request: Request) -> None:
    """Reject cross-site POSTs.

    Browsers send Sec-Fetch-Site on every request, and pages can't forge it, so
    that is checked first. The site's no-referrer policy makes browsers send
    "Origin: null" on form posts, so Origin is only the fallback for old browsers.
    """
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None:
        if fetch_site != "same-origin":
            raise HTTPException(403, "Cross-site request refused.")
        return
    origin = request.headers.get("origin")
    if origin is None:
        raise HTTPException(403, "Missing Origin header.")
    site = urlsplit(config.SITE_URL)
    ours = {f"{site.scheme}://{site.netloc}", f"{request.url.scheme}://{request.url.netloc}"}
    if origin not in ours:
        raise HTTPException(403, "Cross-site request refused.")


async def owned_deck(slug: str, user: dict = Depends(require_user)):
    if slug not in CATALOG or not await accounts.owns(user, slug):
        raise HTTPException(404)
    return CATALOG[slug]


@router.get("/api/me")
async def me(request: Request):
    user = await current_user(request)
    if user is None:
        return {"signed_in": False}
    return {"signed_in": True, "name": user["name"], "email": user["email"],
            "decks": sorted(await accounts.owned_slugs(user))}


@router.get("/api/study/{slug}/queue")
async def study_queue(slug: str, tz: int = 0, user: dict = Depends(require_user),
                      product=Depends(owned_deck)):
    result = await study.queue(user["id"], slug, tz_offset_minutes=tz)
    if result.get("missing"):
        raise HTTPException(404, "This deck's study cards aren't uploaded yet.")
    return result


@router.get("/api/study/decks")
async def study_decks(tz: int = 0, user: dict = Depends(require_user)):
    """The user's decks with today's counts, for the deck list on the study page."""
    return {"decks": await _deck_list(user, tz)}


async def _deck_list(user: dict, tz: int = 0) -> list[dict]:
    slugs = [p.slug for p in CATALOG.values() if p.slug in await accounts.owned_slugs(user)]
    info = await study.overview(user["id"], slugs, tz_offset_minutes=tz)
    return [{"slug": s, "language": CATALOG[s].language, "product": CATALOG[s].product, "owned": True,
             "sample": len(CATALOG[s].study_sample), **info[s]} for s in slugs]


async def _study_decks(user: dict | None, tz: int = 0) -> list[dict]:
    """Every deck for the study page's list: the user's own first, then the rest locked,
    each with a free sample. Signed out, every deck is locked."""
    owned = await _deck_list(user, tz) if user else []
    mine = {d["slug"] for d in owned}
    locked = [{"slug": p.slug, "language": p.language, "product": p.product, "owned": False,
               "ready": False, "sample": len(p.study_sample),
               "for_sale": p.available, "price": p.price_display if p.available else ""}
              for p in CATALOG.values() if p.slug not in mine and not p.hidden and p.study_sample]
    return owned + locked


@router.get("/api/study/{slug}/sample")
async def study_sample(slug: str):
    """A few cards from the deck that anyone can try, signed in or not. They come from the
    public previews file (the same cards as the deck page), never from the .apkg."""
    product = CATALOG.get(slug)
    if product is None or product.hidden or not product.study_sample:
        raise HTTPException(404)
    keys = ("rank", "word", "reading", "pos", "meaning", "before", "blank", "after", "translation", "credit", "lang")
    return {"cards": [{k: c.get(k, "") for k in keys} for c in product.study_sample]}


@router.get("/api/study/{slug}/deck.apkg")
async def study_apkg(slug: str, request: Request, product=Depends(owned_deck)):
    """The deck file itself, for the study page to read in the browser.

    The page asks for ?v=<version> (from ids.json) and keeps the file in its own
    cache, so each device downloads a deck once per version. A matching
    If-None-Match gets 304 without reading the file from storage.
    """
    meta = await study.deck_meta(slug)
    etag = f'"{meta["version"]}"' if meta and meta.get("version") else None
    headers = {"Cache-Control": "private, max-age=31536000, immutable" if etag else "private, no-cache"}
    if etag:
        headers["ETag"] = etag
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
    data = await storage.files.get(product.file)
    if data is None:
        raise HTTPException(404)
    # private: browsers may cache it, shared caches may not (it's paid content).
    return Response(data, media_type="application/octet-stream", headers=headers)


@router.post("/api/study/{slug}/review", dependencies=[Depends(same_origin)])
async def study_review(slug: str, card_id: str = Body(..., max_length=64), rating: int = Body(...),
                       duration_ms: int | None = Body(None),
                       user: dict = Depends(require_user), product=Depends(owned_deck)):
    try:
        return await study.review(user["id"], slug, card_id, rating, duration_ms)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/study/{slug}/settings", dependencies=[Depends(same_origin)])
async def study_settings(slug: str, new_per_day: int = Body(...), desired_retention: float = Body(...),
                         user: dict = Depends(require_user), product=Depends(owned_deck)):
    return await study.save_settings(user["id"], slug, new_per_day, desired_retention)


@router.get("/account/history.csv")
async def history_csv(user: dict = Depends(require_user)):
    return PlainTextResponse(
        await study.review_history_csv(user["id"]), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="cloze-enough-reviews.csv"',
                 "Cache-Control": "no-store"})


@router.post("/auth/logout", dependencies=[Depends(same_origin)])
async def logout(request: Request):
    await accounts.end_session(request.cookies.get(accounts.COOKIE))
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(accounts.COOKIE, path="/")
    response.delete_cookie(accounts.VIEW_COOKIE, path="/")
    return response


@router.get("/auth/dev")
async def dev_login(email: str, name: str = "Dev User", next: str = "/account"):
    """Local development only: sign in as any email, treated as verified."""
    if ON_WORKERS or not config.DEV_LOGIN:
        raise HTTPException(404)
    user = await accounts.sign_in("dev", email.lower(), email, True, name)
    response = RedirectResponse(safe_next(next), status_code=303)
    set_session_cookie(response, await accounts.create_session(user["id"]))
    return response


# ---------- Pages ----------

def _templates():
    from .main import templates  # main imports this module, so look it up late

    return templates


def _signin_redirect(next_path: str) -> RedirectResponse:
    from urllib.parse import quote

    return RedirectResponse(f"/signin?next={quote(next_path)}", status_code=303)


def safe_next(next_path: str | None) -> str:
    """Only same-site paths, so /signin?next= can't send people to another site."""
    if not next_path or not next_path.startswith("/") or next_path.startswith("//") or "\\" in next_path:
        return "/account"
    return next_path


@router.get("/signin", response_class=HTMLResponse)
async def signin_page(request: Request, next: str = "/account"):
    if await current_user(request):
        return RedirectResponse(safe_next(next), status_code=303)
    return _templates().TemplateResponse(request, "signin.html", {
        "next": safe_next(next),
        "google": bool(config.GOOGLE_CLIENT_ID),
        "dev": config.DEV_LOGIN and not ON_WORKERS,
    })


@router.get("/account", response_class=HTMLResponse)
async def account_page(request: Request):
    user = await current_user(request)
    if user is None:
        return _signin_redirect("/account")
    slugs = await accounts.owned_slugs(user)
    decks = []
    for product in CATALOG.values():
        if product.slug in slugs:
            decks.append({"product": product, "can_study": await study.deck_cards(product.slug) is not None})
    return _templates().TemplateResponse(request, "account.html", {
        "user": user, "decks": decks, "is_owner": accounts.is_owner_account(user)})


@router.get("/account/download/{slug}")
async def account_download(slug: str, user: dict = Depends(require_user), product=Depends(owned_deck)):
    data = await storage.files.get(product.file)
    if data is None:
        raise HTTPException(404, "This deck's file isn't uploaded yet. Please contact support.")
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{product.file}"'})


@router.post("/account/delete", dependencies=[Depends(same_origin)])
async def account_delete(request: Request, confirm: str = Form(""), user: dict = Depends(require_user)):
    if confirm.strip().lower() != "delete":
        raise HTTPException(400, 'Type "delete" in the box to confirm.')
    await accounts.delete_user(user["id"])
    response = RedirectResponse("/?account=deleted", status_code=303)
    response.delete_cookie(accounts.COOKIE, path="/")
    return response


@router.post("/owner/view", dependencies=[Depends(same_origin)])
async def owner_view(request: Request, view: str = Form(...), next: str = Form("/")):
    """Switch an owner's public view: "guest", "buyer", or "off" to leave it."""
    if request.state.owner is None:
        raise HTTPException(404)
    response = RedirectResponse(safe_next(next), status_code=303)
    if view in accounts.VIEWS:
        response.set_cookie(accounts.VIEW_COOKIE, view, max_age=86400, httponly=True,
                            secure=config.SITE_URL.startswith("https://"), samesite="lax", path="/")
    else:
        response.delete_cookie(accounts.VIEW_COOKIE, path="/")
    return response


@router.get("/study", response_class=HTMLResponse)
async def study_home(request: Request):
    """The revision page: the user's decks down the side, the chosen deck's cards in the tray."""
    return await _study_page(request, None)


@router.get("/study/{slug}", response_class=HTMLResponse)
async def study_page(request: Request, slug: str):
    if slug not in CATALOG:
        raise HTTPException(404)
    return await _study_page(request, slug)


async def _study_page(request: Request, slug: str | None):
    user = await current_user(request)
    tz = request.cookies.get("ce_tz", "0")
    decks = await _study_decks(user, int(tz) if tz.lstrip("-").isdigit() else 0)
    if slug is not None and slug not in {d["slug"] for d in decks}:
        raise HTTPException(404)  # a hidden deck, or one with no sample cards
    if slug is None and decks:
        # With no deck named, open the first one with cards waiting, else the first ready one.
        def waiting(d):
            return d["owned"] and d["ready"] and any(d["counts"].values())
        pick = (next((d for d in decks if waiting(d)), None) or next((d for d in decks if d["ready"]), None)
                or next((d for d in decks if d["owned"]), decks[0]))
        slug = pick["slug"]
    current = next((d for d in decks if d["slug"] == slug), None)
    return _templates().TemplateResponse(request, "study.html", {
        "product": CATALOG[slug] if slug else None,
        "deck": current,
        "decks": decks,
        "owned_any": any(d["owned"] for d in decks),
        "owned": bool(current and current["owned"]),
        "signed_in": user is not None,
        "prefs": current.get("settings") if current else None,
        "ready": bool(current and current["owned"] and current["ready"]),
    })


# ---------- Owner tools ----------

def require_owner(request: Request) -> dict:
    """Owner pages answer 404 to everyone else, like a missing page."""
    if getattr(request.state, "owner", None) is None:
        raise HTTPException(404)
    return request.state.owner


@router.get("/owner/customers", response_class=HTMLResponse)
async def owner_customers(request: Request, q: str = "", owner: dict = Depends(require_owner)):
    """Look up one buyer: their accounts, orders, decks and what's stopping access."""
    from . import owner as tools

    q = q.strip()[:254]
    result = await tools.lookup(q) if q else None
    response = _templates().TemplateResponse(request, "owner_customers.html", {
        "q": q, "result": result,
        "unlinked": None if q else await tools.unlinked_orders(),
        "site_url": config.SITE_URL, "done": request.query_params.get("done"),
        "catalog_names": {slug: p.name for slug, p in CATALOG.items()},
    })
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@router.post("/owner/orders/{order_id}/link", dependencies=[Depends(same_origin)])
async def owner_link_order(order_id: int, user_id: str = Form(""), q: str = Form(""),
                           owner: dict = Depends(require_owner)):
    from urllib.parse import quote

    from . import owner as tools

    if user_id == "none":
        ok = await tools.unlink_order(order_id)
    else:
        ok = user_id.isdigit() and await tools.link_order(order_id, int(user_id))
    done = "linked" if ok and user_id != "none" else "unlinked" if ok else "failed"
    return RedirectResponse(f"/owner/customers?q={quote(q.strip()[:254])}&done={done}", status_code=303)
