"""Online study with FSRS (the Free Spaced Repetition Scheduler).

The study page reads each deck straight from its .apkg, in the browser
(static/apkg.js): card text, and audio sliced out of the deck file as it plays.
The server only schedules. It needs one small file per deck, study/<slug>/ids.json
in deck storage (KV on Workers, files/ locally), written by scripts/make_study.py
from the same .apkg: the card ids in study order, plus the .apkg's version (a hash)
and size, so browsers know when their cached copy is out of date. The .apkg
itself is served only to users who own the deck, never from /static.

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

# Each deck's ids.json, kept for CARDS_TTL so an updated deck shows up within minutes.
CARDS_TTL = timedelta(minutes=10)
_cards_cache: dict[str, tuple[datetime, dict]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _store():
    return storage.store


def iso(dt: datetime) -> str:
    """One fixed-width UTC format, so timestamps stored as text sort correctly."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def content_key(slug: str, name: str = "cards.json") -> str:
    return f"{STUDY_PREFIX}/{slug}/{name}"


async def deck_meta(slug: str) -> dict | None:
    """The deck's ids.json ({"ids", "version", "bytes", "source"}), or None if not uploaded."""
    cached = _cards_cache.get(slug)
    if cached is None or _now() - cached[0] > CARDS_TTL:
        raw = await storage.files.get(content_key(slug, "ids.json"))
        if raw is None:
            return None
        cached = _cards_cache[slug] = (_now(), json.loads(raw))
    return cached[1]


async def deck_cards(slug: str) -> list[str] | None:
    """The deck's card ids in study order (by frequency), or None if not uploaded."""
    meta = await deck_meta(slug)
    return meta["ids"] if meta else None


def note_of(card_id: str) -> str:
    """Card ids are "<note guid>/<template>"; siblings share the note part."""
    return card_id.rsplit("/", 1)[0]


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
    prefs = await settings(user_id, slug)

    due_rows = await _store().all(
        """SELECT * FROM card_state
           WHERE user_id = ? AND deck_slug = ? AND due <= ? ORDER BY due""",
        (user_id, slug, iso(now + LEARN_AHEAD)))
    due_now = [r for r in due_rows if r["due"] <= iso(now)]
    ahead = [r for r in due_rows if r["due"] > iso(now) and r["state"] != State.Review]

    start = iso(day_start(now, tz_offset_minutes))
    seen_rows = await _store().all(
        "SELECT card_id, introduced_at FROM card_state WHERE user_id = ? AND deck_slug = ?", (user_id, slug))
    seen = {r["card_id"] for r in seen_rows}
    today = [r["card_id"] for r in seen_rows if r["introduced_at"] >= start]
    new_left = max(0, prefs["new_per_day"] - len(today))
    # Like Anki's sibling burying: one new card per word a day, so the Cloze card
    # doesn't follow straight after the Recognise card that gave its answer away.
    busy_notes = {note_of(cid) for cid in today}
    new_ids = []
    for cid in cards:
        if len(new_ids) >= new_left:
            break
        if cid not in seen and note_of(cid) not in busy_notes:
            new_ids.append(cid)
            busy_notes.add(note_of(cid))

    picked = [(r["card_id"], "review" if r["state"] == State.Review else "learning") for r in due_now]
    picked += [(cid, "new") for cid in new_ids]
    if not picked:
        picked = [(r["card_id"], "learning") for r in ahead]

    counts = {
        "new": len(new_ids),
        "learning": sum(1 for r in due_now if r["state"] != State.Review),
        "review": sum(1 for r in due_now if r["state"] == State.Review),
    }
    known = set(cards)
    rows = {r["card_id"]: r for r in due_rows}
    preview = Scheduler(desired_retention=prefs["desired_retention"], enable_fuzzing=False)
    out = [{"id": cid, "kind": kind, "intervals": intervals(preview, rows.get(cid), now)}
           for cid, kind in picked[:limit] if cid in known]
    next_due = None
    if not out:
        row = await _store().one(
            "SELECT min(due) AS due FROM card_state WHERE user_id = ? AND deck_slug = ?", (user_id, slug))
        next_due = row["due"] if row else None
    return {"cards": out, "counts": counts, "next_due": next_due, "settings": prefs}


async def overview(user_id: int, slugs: list[str], tz_offset_minutes: int = 0,
                   now: datetime | None = None) -> dict[str, dict]:
    """Today's counts for each of the user's decks, for the deck list on the study page.

    Learning and review counts are exact. The new count is the daily limit left,
    capped by the cards not yet seen; the queue can show a few fewer, because it
    takes only one new card per word a day.
    """
    now = now or _now()
    start = iso(day_start(now, tz_offset_minutes))
    rows = await _store().all(
        """SELECT deck_slug,
                  SUM(CASE WHEN due <= ? AND state = ? THEN 1 ELSE 0 END) AS review,
                  SUM(CASE WHEN due <= ? AND state != ? THEN 1 ELSE 0 END) AS learning,
                  SUM(CASE WHEN introduced_at >= ? THEN 1 ELSE 0 END) AS today,
                  COUNT(*) AS seen
           FROM card_state WHERE user_id = ? GROUP BY deck_slug""",
        (iso(now), int(State.Review), iso(now), int(State.Review), start, user_id))
    by_deck = {r["deck_slug"]: r for r in rows}
    prefs_rows = await _store().all(
        "SELECT deck_slug, new_per_day, desired_retention FROM study_settings WHERE user_id = ?", (user_id,))
    prefs = {r["deck_slug"]: {"new_per_day": r["new_per_day"], "desired_retention": r["desired_retention"]}
             for r in prefs_rows}
    out = {}
    for slug in slugs:
        meta = await deck_meta(slug)
        p = prefs.get(slug, {"new_per_day": NEW_PER_DAY_DEFAULT, "desired_retention": RETENTION_DEFAULT})
        if meta is None:
            out[slug] = {"ready": False, "settings": p}
            continue
        r = by_deck.get(slug) or {"review": 0, "learning": 0, "today": 0, "seen": 0}
        new = max(0, min(p["new_per_day"] - (r["today"] or 0), len(meta["ids"]) - (r["seen"] or 0)))
        out[slug] = {
            "ready": True,
            "version": meta.get("version", ""),
            "bytes": meta.get("bytes", 0),
            "counts": {"new": new, "learning": r["learning"] or 0, "review": r["review"] or 0},
            "settings": p,
        }
    return out


def intervals(scheduler: Scheduler, row: dict | None, now: datetime) -> list[str]:
    """What Again, Hard, Good and Easy would do to this card, as short labels
    ("1m", "10m", "3d", "2mo") for the answer buttons."""
    out = []
    for rating in Rating:
        card, _ = scheduler.review_card(_to_fsrs(row), rating, review_datetime=now)
        out.append(short_interval(card.due - now))
    return out


def short_interval(delta: timedelta) -> str:
    minutes = max(1, round(delta.total_seconds() / 60))
    if minutes < 60:
        return f"{minutes}m"
    hours = round(minutes / 60)
    if hours < 24:
        return f"{hours}h"
    days = round(minutes / 1440)
    if days < 30:
        return f"{days}d"
    if days < 365:
        return f"{round(days / 30)}mo"
    return f"{days / 365:.1f}y".replace(".0y", "y")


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
    if cards is None or card_id not in cards:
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
