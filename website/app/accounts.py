"""User accounts and sign-in sessions.

A user signs in through a provider (Google; 'dev' in local runs only) and gets a
random session token in an HttpOnly cookie. Only the token's SHA-256 hash is
stored, so the sessions table can't be used to sign in if it ever leaks.

Orders attach to an account in two ways: checkout made while signed in carries
the user id (Stripe's client_reference_id), and signing in with a verified email
claims earlier guest orders placed with that address.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from . import config, storage
from .catalog import CATALOG

COOKIE = "ce_session"
# Owners can look at the site as a visitor would: "guest" (signed out), "buyer"
# (signed in, owning every listed deck, no owner extras) or "own" (signed in,
# owning only what this account really bought, to check a purchase went
# through). Only read for owners.
VIEW_COOKIE = "ce_view"
VIEWS = {"guest": "Signed out", "buyer": "Signed in with decks", "own": "Your own purchases"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _store():
    return storage.store


async def sign_in(provider: str, sub: str, email: str | None, email_verified: bool,
                  name: str | None) -> dict:
    """Find or create the user for this provider identity and refresh their details.

    Returns the user row. Claims guest orders with the same email, but only when
    the provider says the address is verified.
    """
    now = _now().isoformat()
    email = (email or "").strip() or None
    await _store().run(
        """INSERT INTO users (provider, provider_sub, email, email_verified, name, created_at, last_login_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (provider, provider_sub) DO UPDATE SET
             email = excluded.email, email_verified = excluded.email_verified,
             name = excluded.name, last_login_at = excluded.last_login_at""",
        (provider, sub, email, int(bool(email_verified)), name, now, now),
    )
    user = await _store().one(
        "SELECT * FROM users WHERE provider = ? AND provider_sub = ?", (provider, sub))
    if email and email_verified:
        await _store().run(
            "UPDATE orders SET user_id = ? WHERE user_id IS NULL AND lower(email) = lower(?)",
            (user["id"], email),
        )
    return user


async def attach_order(order_id: int, user_ref: str | None, email: str | None) -> None:
    """Put a new order in an account: the one that started checkout (Stripe's
    client_reference_id), else an account whose verified email matches."""
    user = None
    if user_ref and str(user_ref).isdigit():
        user = await _store().one("SELECT id FROM users WHERE id = ?", (int(user_ref),))
    if user is None and email:
        user = await _store().one(
            "SELECT id FROM users WHERE email_verified = 1 AND lower(email) = lower(?) ORDER BY id LIMIT 1",
            (email.strip(),))
    if user is not None:
        await _store().run("UPDATE orders SET user_id = ? WHERE id = ? AND user_id IS NULL",
                           (user["id"], order_id))


async def claim_order(order_id: int, user_id: int) -> bool:
    """Put an order that isn't in any account yet into this one.

    Used when the buyer opens their thank-you page or download link while
    signed in: holding the Checkout Session ID or download token shows they
    bought it. Never moves an order out of another account. Returns True if
    the order is now in this account."""
    await _store().run("UPDATE orders SET user_id = ? WHERE id = ? AND user_id IS NULL",
                       (user_id, order_id))
    row = await _store().one("SELECT user_id FROM orders WHERE id = ?", (order_id,))
    return bool(row) and row["user_id"] == user_id


async def purchased_slugs(user_id: int) -> set[str]:
    """Decks this account bought (orders filed in it), ignoring owner access."""
    rows = await _store().all(
        "SELECT DISTINCT product_slug FROM orders WHERE user_id = ?", (user_id,))
    return {r["product_slug"] for r in rows}


async def create_session(user_id: int) -> str:
    """Start a session; returns the raw token for the cookie."""
    token = secrets.token_urlsafe(32)
    now = _now()
    await _store().run(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (_hash(token), user_id, now.isoformat(),
         (now + timedelta(days=config.SESSION_DAYS)).isoformat()),
    )
    return token


async def user_for_token(token: str | None) -> dict | None:
    if not token or len(token) > 100:
        return None
    row = await _store().one(
        """SELECT users.*, sessions.expires_at AS session_expires FROM sessions
           JOIN users ON users.id = sessions.user_id WHERE sessions.token_hash = ?""",
        (_hash(token),),
    )
    if row is None or datetime.fromisoformat(row["session_expires"]) < _now():
        return None
    return row


async def end_session(token: str | None) -> None:
    if token:
        await _store().run("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))


def is_owner_account(user: dict) -> bool:
    """Accounts listed in OWNER_EMAILS (Ethan) can study and download every deck,
    including ones not on sale yet. Only verified addresses count."""
    if user.get("preview"):
        return False  # an owner looking at the site as a buyer
    email = (user.get("email") or "").lower()
    return bool(email) and bool(user.get("email_verified")) and email in config.OWNER_EMAILS


def apply_view(user: dict | None, view: str | None) -> tuple[dict | None, str | None]:
    """The user the site should act for. For an owner in public view, that is
    nobody ("guest") or a buyer copy of their account ("buyer"); everyone else
    is unchanged. Returns (user to act as, active view or None)."""
    if user is None or view not in VIEWS or not is_owner_account(user):
        return user, None
    if view == "guest":
        return None, view
    return dict(user, preview=view), view


async def owned_slugs(user: dict) -> set[str]:
    """Slugs of every deck this user may study and download."""
    if user.get("preview") == "buyer":
        # Public view as a buyer: as if they had bought every deck on the site.
        return {p.slug for p in CATALOG.values() if not p.hidden}
    if is_owner_account(user):
        return {p.slug for p in CATALOG.values()}
    # Everyone else, and an owner in the "own" view: only decks bought on this account.
    return await purchased_slugs(user["id"])


async def owns(user: dict | None, slug: str) -> bool:
    return user is not None and slug in await owned_slugs(user)


async def delete_user(user_id: int) -> None:
    """Delete an account and all its study data. Orders are kept (they are sales
    records) but detached from the account."""
    for sql in (
        "DELETE FROM review_log WHERE user_id = ?",
        "DELETE FROM card_state WHERE user_id = ?",
        "DELETE FROM study_settings WHERE user_id = ?",
        "DELETE FROM sessions WHERE user_id = ?",
        "UPDATE orders SET user_id = NULL WHERE user_id = ?",
        "DELETE FROM users WHERE id = ?",
    ):
        await _store().run(sql, (user_id,))
