-- Accounts, sign-in sessions and online study (FSRS).
-- Applied to Cloudflare D1 by the deploy workflow; app/db.py applies the same
-- files to local SQLite.

CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    provider        TEXT NOT NULL,          -- 'google' (or 'dev' in local runs)
    provider_sub    TEXT NOT NULL,          -- the provider's stable user id
    email           TEXT,
    email_verified  INTEGER NOT NULL DEFAULT 0,
    name            TEXT,
    created_at      TEXT NOT NULL,
    last_login_at   TEXT,
    UNIQUE (provider, provider_sub)
);
CREATE INDEX IF NOT EXISTS users_email ON users (lower(email));

-- Only a SHA-256 hash of each session token is stored, so a leaked database
-- can't be used to sign in.
CREATE TABLE IF NOT EXISTS sessions (
    token_hash      TEXT PRIMARY KEY,
    user_id         INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at      TEXT NOT NULL,
    expires_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user ON sessions (user_id);

-- Orders belong to an account when bought while signed in, or once the buyer
-- signs in with the same (verified) email address.
ALTER TABLE orders ADD COLUMN user_id INTEGER REFERENCES users (id);
CREATE INDEX IF NOT EXISTS orders_user ON orders (user_id);

CREATE TABLE IF NOT EXISTS study_settings (
    user_id             INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    deck_slug           TEXT NOT NULL,
    new_per_day         INTEGER NOT NULL DEFAULT 20,
    desired_retention   REAL NOT NULL DEFAULT 0.9,
    PRIMARY KEY (user_id, deck_slug)
);

-- FSRS memory state, one row per card a user has seen.
CREATE TABLE IF NOT EXISTS card_state (
    user_id         INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    deck_slug       TEXT NOT NULL,
    card_id         TEXT NOT NULL,
    state           INTEGER NOT NULL,       -- 1 learning, 2 review, 3 relearning
    step            INTEGER,
    stability       REAL,
    difficulty      REAL,
    due             TEXT NOT NULL,          -- ISO 8601, UTC
    last_review     TEXT,
    reps            INTEGER NOT NULL DEFAULT 0,
    lapses          INTEGER NOT NULL DEFAULT 0,
    introduced_at   TEXT NOT NULL,          -- first review, for the new-cards-a-day limit
    PRIMARY KEY (user_id, deck_slug, card_id)
);
CREATE INDEX IF NOT EXISTS card_state_due ON card_state (user_id, deck_slug, due);

-- Every answer, kept for history export and future FSRS parameter optimisation.
CREATE TABLE IF NOT EXISTS review_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    deck_slug       TEXT NOT NULL,
    card_id         TEXT NOT NULL,
    rating          INTEGER NOT NULL,       -- 1 Again, 2 Hard, 3 Good, 4 Easy
    reviewed_at     TEXT NOT NULL,
    duration_ms     INTEGER,
    state_before    INTEGER,                -- 0 new, else the card_state.state before
    due_after       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS review_log_user ON review_log (user_id, deck_slug, reviewed_at);
