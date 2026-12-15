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
    created_at      TEXT NOT NULL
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
