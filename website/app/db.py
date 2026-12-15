"""Tiny SQLite layer: one table of orders, one row per paid Checkout Session."""
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT NOT NULL UNIQUE,   -- Stripe Checkout Session ID (idempotency key)
    product_slug    TEXT NOT NULL,
    email           TEXT,
    amount_total    INTEGER,                -- in the smallest currency unit
    currency        TEXT,
    download_token  TEXT NOT NULL UNIQUE,
    expires_at      TEXT NOT NULL,
    download_count  INTEGER NOT NULL DEFAULT 0,
    email_sent      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    last_resend_at  TEXT                    -- last "resend my link" email, for rate limiting
);
"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


@contextmanager
def connect():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        # Databases created before the resend feature lack this column.
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(orders)")}
        if "last_resend_at" not in columns:
            conn.execute("ALTER TABLE orders ADD COLUMN last_resend_at TEXT")


def create_order_if_new(session_id, product_slug, email, amount_total, currency):
    """Insert an order for this session unless one exists.

    Returns (order_row, created). Safe to call many times for the same session,
    which matters because Stripe can deliver a webhook more than once and the
    success page may also try to fulfil the order.
    """
    token = secrets.token_urlsafe(32)
    expires = (_now() + timedelta(days=config.DOWNLOAD_LINK_DAYS)).isoformat()
    with connect() as conn:
        cur = conn.execute(
            """INSERT OR IGNORE INTO orders
               (session_id, product_slug, email, amount_total, currency,
                download_token, expires_at, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (session_id, product_slug, email, amount_total, currency,
             token, expires, _now().isoformat()),
        )
        created = cur.rowcount == 1
        row = conn.execute(
            "SELECT * FROM orders WHERE session_id = ?", (session_id,)
        ).fetchone()
    return row, created


def get_order_by_session(session_id):
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM orders WHERE session_id = ?", (session_id,)
        ).fetchone()


def mark_email_sent(order_id: int) -> None:
    with connect() as conn:
        conn.execute("UPDATE orders SET email_sent = 1 WHERE id = ?", (order_id,))


def claim_download(token: str):
    """Validate a download token and count the download atomically.

    Returns the order row if the download is allowed, or a string reason if not.
    """
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE download_token = ?", (token,)
        ).fetchone()
        if row is None:
            return "not_found"
        if datetime.fromisoformat(row["expires_at"]) < _now():
            return "expired"
        cur = conn.execute(
            """UPDATE orders SET download_count = download_count + 1
               WHERE id = ? AND download_count < ?""",
            (row["id"], config.MAX_DOWNLOADS),
        )
        if cur.rowcount == 0:
            return "limit"
        return row


def orders_for_email(email: str):
    """All orders placed with this email address (case-insensitive), newest first."""
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM orders WHERE lower(email) = lower(?) ORDER BY id DESC",
            (email.strip(),),
        ).fetchall()


def recently_resent(orders, cooldown: timedelta) -> bool:
    """True if any of these orders had a link resent within the cooldown."""
    cutoff = _now() - cooldown
    return any(
        o["last_resend_at"] and datetime.fromisoformat(o["last_resend_at"]) > cutoff
        for o in orders
    )


def new_link_values() -> tuple[str, str]:
    """A fresh (download_token, expires_at) pair."""
    expires = (_now() + timedelta(days=config.DOWNLOAD_LINK_DAYS)).isoformat()
    return secrets.token_urlsafe(32), expires


def replace_links(new_links: dict[int, tuple[str, str]]) -> None:
    """Give orders new download links and reset their download counts.

    new_links maps order id -> (download_token, expires_at). The old tokens stop
    working, so a link that leaked can't be reused once the buyer asks for a new one.
    """
    now = _now().isoformat()
    with connect() as conn:
        for order_id, (token, expires) in new_links.items():
            conn.execute(
                """UPDATE orders SET download_token = ?, expires_at = ?,
                   download_count = 0, last_resend_at = ? WHERE id = ?""",
                (token, expires, now, order_id),
            )


def all_orders(limit: int = 500):
    """Most recent orders first, for the admin page."""
    with connect() as conn:
        return conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
