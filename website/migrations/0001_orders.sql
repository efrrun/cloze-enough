-- Orders table, one row per paid Stripe Checkout Session.
-- Applied to Cloudflare D1 by the deploy workflow (wrangler d1 migrations apply).
-- app/db.py holds the same schema for local SQLite runs.
CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT NOT NULL UNIQUE,
    product_slug    TEXT NOT NULL,
    email           TEXT,
    amount_total    INTEGER,
    currency        TEXT,
    download_token  TEXT NOT NULL UNIQUE,
    expires_at      TEXT NOT NULL,
    download_count  INTEGER NOT NULL DEFAULT 0,
    email_sent      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    last_resend_at  TEXT
);
