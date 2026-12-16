"""Sign in with Google (OpenID Connect, authorization code flow with PKCE).

1. /auth/google sends the browser to Google with a random `state` and a PKCE
   challenge. The state, the PKCE verifier and where to go afterwards ride in a
   short-lived HttpOnly cookie, so no server-side storage is needed.
2. Google sends the browser back to /auth/google/callback with a code. We check
   the state against the cookie, swap the code for tokens at Google's token
   endpoint (server to server, over HTTPS, with our client secret), and read the
   ID token's claims. Because it comes straight from Google over TLS, Google's
   docs allow skipping the signature check; we still check issuer, audience and
   expiry.

Only `openid email profile` is asked for, so the Google app needs no verification.
"""
import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import accounts, config, net
from .account_routes import safe_next, set_session_cookie

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
FLOW_COOKIE = "ce_oauth"
FLOW_MINUTES = 10

router = APIRouter()


def redirect_uri() -> str:
    return f"{config.SITE_URL}/auth/google/callback"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _claims(id_token: str) -> dict:
    payload = id_token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


@router.get("/auth/google")
async def google_start(next: str = "/account"):
    if not config.GOOGLE_CLIENT_ID:
        raise HTTPException(404)
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    query = urlencode({
        "client_id": config.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    response = RedirectResponse(f"{AUTH_URL}?{query}", status_code=303)
    response.set_cookie(FLOW_COOKIE, json.dumps([state, verifier, safe_next(next)]),
                        max_age=FLOW_MINUTES * 60, httponly=True,
                        secure=config.SITE_URL.startswith("https://"), samesite="lax",
                        path="/auth/google")
    return response


def _fail(message: str) -> HTTPException:
    return HTTPException(400, message)


@router.get("/auth/google/callback")
async def google_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    if not config.GOOGLE_CLIENT_ID:
        raise HTTPException(404)
    try:
        saved_state, verifier, next_path = json.loads(request.cookies.get(FLOW_COOKIE, ""))
    except (ValueError, TypeError):
        raise _fail("Your sign-in took too long or was started in another browser. Please try again.")
    if error:
        # The user pressed Cancel on Google's page: just go back.
        return RedirectResponse("/signin", status_code=303)
    if not code or not secrets.compare_digest(state, saved_state):
        raise _fail("That sign-in link isn't valid. Please try again.")

    body, status, _ = await net.request(
        "POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
        urlencode({
            "code": code,
            "client_id": config.GOOGLE_CLIENT_ID,
            "client_secret": config.GOOGLE_CLIENT_SECRET,
            "redirect_uri": redirect_uri(),
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        }).encode())
    if status != 200:
        raise HTTPException(502, "Google didn't accept the sign-in. Please try again.")
    try:
        claims = _claims(json.loads(body)["id_token"])
    except (ValueError, KeyError, IndexError):
        raise HTTPException(502, "Google sent an answer we couldn't read. Please try again.")
    if (claims.get("iss") not in ISSUERS or claims.get("aud") != config.GOOGLE_CLIENT_ID
            or float(claims.get("exp", 0)) < time.time() or not claims.get("sub")):
        raise _fail("That sign-in couldn't be verified. Please try again.")

    user = await accounts.sign_in("google", str(claims["sub"]), claims.get("email"),
                                  claims.get("email_verified") in (True, "true"), claims.get("name"))
    response = RedirectResponse(next_path, status_code=303)
    response.delete_cookie(FLOW_COOKIE, path="/auth/google")
    set_session_cookie(response, await accounts.create_session(user["id"]))
    return response
