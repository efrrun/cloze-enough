"""Owner tools: look up one buyer and see why they do or don't have a deck.

Only accounts in OWNER_EMAILS reach these (see owner_routes). Every check here
reads the real records: an owner's own purchases are shown as purchases, not
the every-deck access owners get on the rest of the site.
"""
from . import accounts, storage, study
from .catalog import CATALOG


def _store():
    return storage.store


def _deck_name(slug: str) -> str:
    return CATALOG[slug].name if slug in CATALOG else slug


async def _accounts_matching(q: str) -> list[dict]:
    params = [f"%{q.lower()}%", q]
    sql = "SELECT * FROM users WHERE lower(email) LIKE ? OR provider_sub = ?"
    if q.isdigit():
        sql += " OR id = ?"
        params.append(int(q))
    return await _store().all(sql + " ORDER BY id LIMIT 20", tuple(params))


async def _orders_matching(q: str, user_ids: list[int]) -> list[dict]:
    params: list = [f"%{q.lower()}%", q]
    sql = "lower(orders.email) LIKE ? OR orders.session_id = ?"
    if q.lstrip("#").isdigit():
        sql += " OR orders.id = ?"
        params.append(int(q.lstrip("#")))
    if user_ids:
        sql += f" OR orders.user_id IN ({','.join('?' * len(user_ids))})"
        params += user_ids
    return await _store().all(
        f"""SELECT orders.*, users.email AS account_email, users.email_verified AS account_verified
            FROM orders LEFT JOIN users ON users.id = orders.user_id
            WHERE {sql} ORDER BY orders.id DESC LIMIT 100""", tuple(params))


async def unlinked_orders(limit: int = 50) -> list[dict]:
    """Paid orders that aren't in any account, newest first."""
    return await _store().all(
        "SELECT * FROM orders WHERE user_id IS NULL ORDER BY id DESC LIMIT ?", (limit,))


async def _account_report(user: dict) -> dict:
    uid = user["id"]
    purchased = await accounts.purchased_slugs(uid)
    sessions = await _store().one(
        "SELECT count(*) AS n, max(created_at) AS last FROM sessions WHERE user_id = ?", (uid,))
    progress = {r["deck_slug"]: r for r in await _store().all(
        """SELECT deck_slug, count(*) AS cards, max(last_review) AS last_review
           FROM card_state WHERE user_id = ? GROUP BY deck_slug""", (uid,))}
    reviews = await _store().one("SELECT count(*) AS n FROM review_log WHERE user_id = ?", (uid,))
    is_owner = accounts.is_owner_account(user)

    issues = []
    if not user["email_verified"]:
        issues.append(("problem", "Google hasn't verified this email address, so orders placed as a "
                                  "guest with it are not filed here automatically. Link them below."))
    if is_owner:
        issues.append(("note", "Owner account: it can study and download every deck whatever it bought. "
                               "The decks listed here are only the ones it really bought. To see the site "
                               "as this account would without owner access, use the Your own purchases view."))
    if not purchased:
        issues.append(("note", "No orders are filed in this account."))
    decks = []
    for slug in sorted(purchased | set(progress)):
        p = progress.get(slug)
        online = await study.deck_meta(slug) is not None
        decks.append({
            "slug": slug, "name": _deck_name(slug), "bought": slug in purchased,
            "cards": p["cards"] if p else 0, "last_review": p["last_review"] if p else None,
            "online": online,
        })
        if slug not in CATALOG:
            issues.append(("problem", f"Bought {slug}, which is no longer in the catalogue, so it can't be "
                                      "studied or downloaded."))
        elif slug in purchased and not online and not CATALOG[slug].hidden:
            issues.append(("problem", f"{_deck_name(slug)} isn't online yet (no study files in deck storage), "
                                      "so Study online and the account download can't serve it."))
        if slug not in purchased and p:
            issues.append(("note", f"Has study progress in {_deck_name(slug)} without an order "
                                   "(owner access, or an order that was moved away)."))
    return {"user": user, "is_owner": is_owner, "decks": decks, "issues": issues,
            "sessions": sessions["n"] if sessions else 0,
            "last_session": sessions["last"] if sessions else None,
            "reviews": reviews["n"] if reviews else 0}


async def _order_issues(order: dict, users_by_email: dict[str, list[dict]]) -> list[tuple[str, str]]:
    issues = []
    email = (order["email"] or "").lower()
    if order["product_slug"] not in CATALOG:
        issues.append(("problem", "This deck is no longer in the catalogue."))
    if order["user_id"] is None:
        same = users_by_email.get(email, [])
        if not email:
            issues.append(("problem", "Not in any account, and Stripe gave no email. Link it to the buyer's account."))
        elif not same:
            issues.append(("problem", f"Not in any account. Nobody has signed in with {order['email']} yet; "
                                      "it is filed automatically when they sign in with Google using that "
                                      "address, or link it to their account here."))
        elif not any(u["email_verified"] for u in same):
            issues.append(("problem", f"Not in any account. An account uses {order['email']}, but Google "
                                      "hasn't verified it. Link it here if it's the buyer."))
        else:
            issues.append(("problem", "Not in any account, although a verified account uses this email. "
                                      "Signing in again files it; or link it here."))
    elif order["account_email"] and email and order["account_email"].lower() != email:
        issues.append(("note", f"Paid with {order['email']}, filed in {order['account_email']} "
                               "(bought while signed in, or linked by hand)."))
    if not order["email_sent"] and email:
        issues.append(("note", "The download email wasn't sent (no email service, or it failed). "
                               "The buyer still has the thank-you page and Your decks."))
    return issues


async def lookup(q: str) -> dict:
    """Everything about the accounts and orders matching an email (or part of
    one), an account id, a Google id, an order number or a Checkout Session ID."""
    q = q.strip()
    users = await _accounts_matching(q)
    orders = await _orders_matching(q, [u["id"] for u in users])
    # Accounts for orders found by email or session that the search missed.
    known = {u["id"] for u in users}
    for o in orders:
        if o["user_id"] is not None and o["user_id"] not in known:
            extra = await _store().one("SELECT * FROM users WHERE id = ?", (o["user_id"],))
            if extra:
                users.append(extra)
                known.add(extra["id"])
    # Accounts with each order's checkout email, to explain unfiled orders.
    users_by_email: dict[str, list[dict]] = {}
    for email in {(o["email"] or "").lower() for o in orders if o["email"]}:
        users_by_email[email] = await _store().all(
            "SELECT * FROM users WHERE lower(email) = ?", (email,))
        for u in users_by_email[email]:
            if u["id"] not in known:
                users.append(u)
                known.add(u["id"])
    reports = [await _account_report(u) for u in users]
    order_rows = [{"order": o, "name": _deck_name(o["product_slug"]),
                   "issues": await _order_issues(o, users_by_email)} for o in orders]
    return {"q": q, "accounts": reports, "orders": order_rows}


async def link_order(order_id: int, user_id: int) -> bool:
    """File an order in an account, moving it if it's in another one."""
    if await _store().one("SELECT id FROM users WHERE id = ?", (user_id,)) is None:
        return False
    return await _store().run("UPDATE orders SET user_id = ? WHERE id = ?", (user_id, order_id)) == 1


async def unlink_order(order_id: int) -> bool:
    return await _store().run("UPDATE orders SET user_id = NULL WHERE id = ?", (order_id,)) == 1
