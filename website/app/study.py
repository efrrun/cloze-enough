"""Online study with FSRS (the Free Spaced Repetition Scheduler).

Card text for each deck lives in deck storage (KV on Workers, files/ locally) at
study/<slug>/cards.json, written by scripts/make_study.py from a built .apkg.
It is served only to users who own the deck, never from /static.

Scheduling uses the `fsrs` package (py-fsrs, MIT) on the server. Each answer
updates card_state and appends to review_log, so progress follows the user
between devices.
"""
import json
from datetime import datetime, timedelta, timezone

from fsrs import Card, Rating, Scheduler, State

from . import storage

STUDY_PREFIX = "study"
NEW_PER_DAY_DEFAULT = 20
RETENTION_DEFAULT = 0.9
# The study day rolls over at 4 a.m. local time, as in Anki.
DAY_ROLLOVER_HOURS = 4
# When nothing else is due, learning cards due this soon are shown early.
LEARN_AHEAD = timedelta(minutes=20)

_cards_cache: dict[str, list[dict]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _store():
    return storage.store


def iso(dt: datetime) -> str:
    """One fixed-width UTC format, so timestamps stored as text sort correctly."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def content_key(slug: str, name: str = "cards.json") -> str:
    return f"{STUDY_PREFIX}/{slug}/{name}"


async def deck_cards(slug: str) -> list[dict] | None:
    """The deck's cards in study order (by frequency), or None if not uploaded."""
    if slug not in _cards_cache:
        raw = await storage.files.get(content_key(slug))
        if raw is None:
            return None
        _cards_cache[slug] = json.loads(raw)["cards"]
    return _cards_cache[slug]


def clear_cache() -> None:
    _cards_cache.clear()


def day_start(now: datetime, tz_offset_minutes: int) -> datetime:
    """Start of the user's study day, in UTC. tz_offset_minutes is the browser's
    getTimezoneOffset(): UTC minus local time, so Pacific Standard Time is +480."""
    offset = timedelta(minutes=max(-14 * 60, min(14 * 60, tz_offset_minutes)))
    local = now - offset
    start = local.replace(hour=DAY_ROLLOVER_HOURS, minute=0, second=0, microsecond=0)
    if local < start:
        start -= timedelta(days=1)
    return start + offset


async def settings(user_id: int, slug: str) -> dict:
    row = await _store().one(
        "SELECT new_per_day, desired_retention FROM study_settings WHERE user_id = ? AND deck_slug = ?",
        (user_id, slug))
    return row or {"new_per_day": NEW_PER_DAY_DEFAULT, "desired_retention": RETENTION_DEFAULT}


async def save_settings(user_id: int, slug: str, new_per_day: int, desired_retention: float) -> dict:
    new_per_day = max(0, min(200, int(new_per_day)))
    desired_retention = max(0.7, min(0.97, float(desired_retention)))
    await _store().run(
        """INSERT INTO study_settings (user_id, deck_slug, new_per_day, desired_retention)
           VALUES (?, ?, ?, ?)
           ON CONFLICT (user_id, deck_slug) DO UPDATE SET
             new_per_day = excluded.new_per_day, desired_retention = excluded.desired_retention""",
        (user_id, slug, new_per_day, desired_retention))
    return {"new_per_day": new_per_day, "desired_retention": desired_retention}


async def queue(user_id: int, slug: str, tz_offset_minutes: int = 0, limit: int = 20,
                now: datetime | None = None) -> dict:
    """The next cards to show and today's counts.

    Order: reviews and learning cards due now (oldest first), then new cards up
    to the daily limit (in deck order), then learning cards due within
    LEARN_AHEAD if nothing else is left.
    """
    now = now or _now()
    cards = await deck_cards(slug)
    if cards is None:
        return {"cards": [], "counts": {"new": 0, "learning": 0, "review": 0}, "missing": True}
    by_id = {c["id"]: c for c in cards}
    prefs = await settings(user_id, slug)

    due_rows = await _store().all(
        """SELECT card_id, state, due FROM card_state
           WHERE user_id = ? AND deck_slug = ? AND due <= ? ORDER BY due""",
        (user_id, slug, iso(now + LEARN_AHEAD)))
    due_now = [r for r in due_rows if r["due"] <= iso(now)]
    ahead = [r for r in due_rows if r["due"] > iso(now) and r["state"] != State.Review]

    start = iso(day_start(now, tz_offset_minutes))
    introduced = await _store().one(
        "SELECT count(*) AS n FROM card_state WHERE user_id = ? AND deck_slug = ? AND introduced_at >= ?",
        (user_id, slug, start))
    new_left = max(0, prefs["new_per_day"] - int(introduced["n"]))
    seen = {r["card_id"] for r in await _store().all(
        "SELECT card_id FROM card_state WHERE user_id = ? AND deck_slug = ?", (user_id, slug))}
    new_ids = [c["id"] for c in cards if c["id"] not in seen][:new_left]

    picked = [(r["card_id"], "review" if r["state"] == State.Review else "learning") for r in due_now]
    picked += [(cid, "new") for cid in new_ids]
    if not picked:
        picked = [(r["card_id"], "learning") for r in ahead]

    counts = {
        "new": len(new_ids),
        "learning": sum(1 for r in due_now if r["state"] != State.Review),
        "review": sum(1 for r in due_now if r["state"] == State.Review),
    }
    out = [dict(by_id[cid], kind=kind) for cid, kind in picked[:limit] if cid in by_id]
    next_due = None
    if not out:
        row = await _store().one(
            "SELECT min(due) AS due FROM card_state WHERE user_id = ? AND deck_slug = ?", (user_id, slug))
        next_due = row["due"] if row else None
    return {"cards": out, "counts": counts, "next_due": next_due, "settings": prefs}


def _to_fsrs(row: dict | None) -> Card:
    if row is None:
        return Card(card_id=0)
    return Card(
        card_id=0,
        state=State(row["state"]),
        step=row["step"],
        stability=row["stability"],
        difficulty=row["difficulty"],
        due=datetime.fromisoformat(row["due"]),
        last_review=datetime.fromisoformat(row["last_review"]) if row["last_review"] else None,
    )


async def review(user_id: int, slug: str, card_id: str, rating: int,
                 duration_ms: int | None = None, now: datetime | None = None) -> dict:
    """Record one answer and reschedule the card. Raises ValueError for a card
    that isn't in the deck or a rating outside 1 to 4."""
    now = now or _now()
    cards = await deck_cards(slug)
    if cards is None or not any(c["id"] == card_id for c in cards):
        raise ValueError("unknown card")
    if rating not in (1, 2, 3, 4):
        raise ValueError("rating must be 1 to 4")
    if duration_ms is not None:
        duration_ms = max(0, min(int(duration_ms), 10 * 60 * 1000))

    row = await _store().one(
        "SELECT * FROM card_state WHERE user_id = ? AND deck_slug = ? AND card_id = ?",
        (user_id, slug, card_id))
    prefs = await settings(user_id, slug)
    scheduler = Scheduler(desired_retention=prefs["desired_retention"])
    card, _ = scheduler.review_card(_to_fsrs(row), Rating(rating), review_datetime=now)

    lapse = int(row is not None and row["state"] == State.Review and rating == 1)
    await _store().run(
        """INSERT INTO card_state (user_id, deck_slug, card_id, state, step, stability, difficulty,
                                   due, last_review, reps, lapses, introduced_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
           ON CONFLICT (user_id, deck_slug, card_id) DO UPDATE SET
             state = excluded.state, step = excluded.step, stability = excluded.stability,
             difficulty = excluded.difficulty, due = excluded.due, last_review = excluded.last_review,
             reps = card_state.reps + 1, lapses = card_state.lapses + excluded.lapses""",
        (user_id, slug, card_id, int(card.state), card.step, card.stability, card.difficulty,
         iso(card.due), iso(now), lapse, iso(now)))
    await _store().run(
        """INSERT INTO review_log (user_id, deck_slug, card_id, rating, reviewed_at, duration_ms,
                                   state_before, due_after)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (user_id, slug, card_id, rating, iso(now), duration_ms,
         row["state"] if row else 0, iso(card.due)))
    return {"card_id": card_id, "state": int(card.state), "due": iso(card.due)}


async def review_history_csv(user_id: int) -> str:
    """Every answer this user has given, as CSV, for the data export."""
    import csv
    import io

    rows = await _store().all(
        """SELECT deck_slug, card_id, rating, reviewed_at, duration_ms, state_before, due_after
           FROM review_log WHERE user_id = ? ORDER BY id""", (user_id,))
    buf = io.StringIO()
    fields = ["deck_slug", "card_id", "rating", "reviewed_at", "duration_ms", "state_before", "due_after"]
    writer = csv.DictWriter(buf, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
