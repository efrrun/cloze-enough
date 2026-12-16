"""Routes for accounts and online study.

JSON endpoints under /api are for the study page's own script. Every POST checks
that the request came from this site (Origin header), on top of the SameSite=Lax
session cookie, so other sites can't submit answers or sign people out.
"""
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse

from . import accounts, config, study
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
    """Reject cross-site POSTs. Browsers always send Origin on POST from scripts and forms."""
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
    return response


@router.get("/auth/dev")
async def dev_login(email: str, name: str = "Dev User"):
    """Local development only: sign in as any email, treated as verified."""
    if ON_WORKERS or not config.DEV_LOGIN:
        raise HTTPException(404)
    user = await accounts.sign_in("dev", email.lower(), email, True, name)
    response = RedirectResponse("/", status_code=303)
    set_session_cookie(response, await accounts.create_session(user["id"]))
    return response
