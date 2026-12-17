"""Orders: one row per paid Checkout Session.

Works the same on SQLite (local, tests, Docker) and Cloudflare D1, through
app.storage. Every function is async because D1 is.
"""
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from . import config, storage

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT NOT NULL UNIQUE,   -- Stripe Checkout Session ID (idempotency key)
    product_slug    TEXT NOT NULL,
    email           TEXT,
    amount_total    INTEGER,                -- in the smallest currency unit
    currency        TEXT,
    download_token  TEXT NOT NULL UNIQUE,
    expires_at      TEXT NOT NULL,          -- unused: links no longer expire
    download_count  INTEGER NOT NULL DEFAULT 0,  -- shown to the owner, never a cap
    email_sent      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    last_resend_at  TEXT                    -- last "resend my link" email, for rate limiting
);
"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _store():
    return storage.store


@contextmanager
def connect():
    """A plain SQLite connection to the local database (for tests and scripts)."""
    import sqlite3

    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


MIGRATIONS_DIR = config.BASE_DIR / "migrations"


def init_db() -> None:
    """Use local SQLite and the files folder, creating the tables if needed.

    Applies migrations/0002 onwards (the files D1 gets) once each, recorded in
    local_migrations. 0001 is SCHEMA above.
    """
    store = storage.SQLiteStore(config.DB_PATH)
    store.executescript(SCHEMA)
    with connect() as conn:
        # Databases created before the resend feature lack this column.
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(orders)")}
        if "last_resend_at" not in columns:
            conn.execute("ALTER TABLE orders ADD COLUMN last_resend_at TEXT")
        conn.execute("CREATE TABLE IF NOT EXISTS local_migrations (name TEXT PRIMARY KEY)")
        done = {r["name"] for r in conn.execute("SELECT name FROM local_migrations")}
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name.startswith("0001") or path.name in done:
            continue
        store.executescript(path.read_text(encoding="utf-8")
                            + f"\nINSERT INTO local_migrations VALUES ('{path.name}');")
    storage.store = store
    storage.files = storage.DirFiles(config.FILES_DIR)


async def create_order_if_new(session_id, product_slug, email, amount_total, currency):
    """Insert an order for this session unless one exists.

    Returns (order_row, created). Safe to call many times for the same session,
    which matters because Stripe can deliver a webhook more than once and the
    success page may also try to fulfil the order.
    """
    token, expires = new_link_values()
    changed = await _store().run(
        """INSERT OR IGNORE INTO orders
           (session_id, product_slug, email, amount_total, currency,
            download_token, expires_at, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (session_id, product_slug, email, amount_total, currency,
         token, expires, _now().isoformat()),
    )
    return await get_order_by_session(session_id), changed == 1


async def get_order_by_session(session_id):
    return await _store().one("SELECT * FROM orders WHERE session_id = ?", (session_id,))


async def mark_email_sent(order_id: int) -> None:
    await _store().run("UPDATE orders SET email_sent = 1 WHERE id = ?", (order_id,))


async def claim_download(token: str):
    """Look up a download token and count the download.

    Links never expire and have no download cap (Ethan, Dec 2026): the count is
    kept only so the owner tools can show whether a buyer has downloaded.
    Returns the order row, or the string "not_found".
    """
    row = await _store().one("SELECT * FROM orders WHERE download_token = ?", (token,))
    if row is None:
        return "not_found"
    await _store().run(
        "UPDATE orders SET download_count = download_count + 1 WHERE id = ?", (row["id"],))
    return row


async def orders_for_email(email: str):
    """All orders placed with this email address (case-insensitive), newest first."""
    return await _store().all(
        "SELECT * FROM orders WHERE lower(email) = lower(?) ORDER BY id DESC",
        (email.strip(),),
    )


def recently_resent(orders, cooldown: timedelta) -> bool:
    """True if any of these orders had a link resent within the cooldown."""
    cutoff = _now() - cooldown
    return any(
        o["last_resend_at"] and datetime.fromisoformat(o["last_resend_at"]) > cutoff
        for o in orders
    )


# orders.expires_at is NOT NULL from the first schema; links no longer expire.
NO_EXPIRY = "never"


def new_link_values() -> tuple[str, str]:
    """A fresh (download_token, expires_at) pair. Links don't expire."""
    return secrets.token_urlsafe(32), NO_EXPIRY


async def replace_links(new_links: dict[int, tuple[str, str]]) -> None:
    """Give orders new download links and reset their download counts.

    new_links maps order id -> (download_token, expires_at). The old tokens stop
    working, so a link that leaked can't be reused once the buyer asks for a new one.
    """
    now = _now().isoformat()
    for order_id, (token, expires) in new_links.items():
        await _store().run(
            """UPDATE orders SET download_token = ?, expires_at = ?,
               download_count = 0, last_resend_at = ? WHERE id = ?""",
            (token, expires, now, order_id),
        )


async def all_orders(limit: int = 500):
    """Most recent orders first, for the admin page, with the account each is in."""
    return await _store().all(
        """SELECT orders.*, users.email AS account_email FROM orders
           LEFT JOIN users ON users.id = orders.user_id ORDER BY orders.id DESC LIMIT ?""",
        (limit,))
