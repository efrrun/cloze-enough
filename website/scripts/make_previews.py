"""Pick sample cards from a built deck for the website's deck pages.

Usage (from website/):
    python scripts/make_previews.py "path/to/Cloze Enough - Tagalog - Core 2000.apkg" tagalog-core-2000

Writes previews/<slug>.json. The first three cards are the tap-to-reveal cards on
the felt at the top of the page (stepped through with arrows; HERO_CARDS in
app/catalog.py); the rest are shown below as a sample spread across the deck's
frequency range. Pass --ranks 120,450,... to choose cards by hand instead.

It also writes "sample": the cards above plus a few more, SAMPLE_CARDS in all, which
anyone can try on the study page (/study/<slug>, "Sample 10 cards") without owning
the deck. To add the sample without changing the deck page's cards, pass their
ranks back with --ranks.

Re-run this after every rebuild that a deck page should reflect, and after
native review, so the website never shows a card the deck no longer has.
"""
import argparse
import html
import json
import re
import sqlite3
import tempfile
import zipfile
from pathlib import Path

VOCAB_MODEL = "Cloze Enough: Vocab"
# Rank bands to sample from, so buyers see easy and hard words alike.
BANDS = [(30, 300), (1, 250), (250, 500), (500, 800), (800, 1100), (1100, 1400), (1400, 1700), (1700, 2000)]
# Extra bands for the study page's sample, once the cards above are in it.
SAMPLE_BANDS = [(1, 500), (500, 2000)]
SAMPLE_CARDS = 10
CONTENT_POS = {"noun", "verb", "adjective", "adverb"}
BOLD = re.compile(r"<b>(.*?)</b>", re.S)
TAG = re.compile(r"<[^>]+>")


def read_notes(apkg: Path) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(apkg) as z:
        name = "collection.anki21" if "collection.anki21" in z.namelist() else "collection.anki2"
        db = z.extract(name, tmp)
        conn = sqlite3.connect(db)
        models = json.loads(conn.execute("SELECT models FROM col").fetchone()[0])
        model = next(m for m in models.values() if m["name"] == VOCAB_MODEL)
        fields = [f["name"] for f in model["flds"]]
        rows = conn.execute("SELECT flds FROM notes WHERE mid = ?", (int(model["id"]),)).fetchall()
        conn.close()
    return [dict(zip(fields, r[0].split("\x1f"))) for r in rows]


def plain(s: str) -> str:
    return html.unescape(TAG.sub("", s)).strip()


def to_card(n: dict) -> dict | None:
    m = BOLD.findall(n.get("Sentence", ""))
    if len(m) != 1 or not n.get("SentenceEnglish"):
        return None
    sentence = n["Sentence"].replace("\xa0", " ").replace("&nbsp;", " ")  # keep the spaces around the blank
    before, _, after = sentence.partition(f"<b>{m[0]}</b>")
    return {
        "rank": int(n["Rank"]),
        "word": plain(n["Word"]),
        "reading": plain(n.get("Reading", "")),
        "pos": plain(n.get("POS", "")),
        "meaning": plain(n.get("Meaning", "")),
        "before": plain(before) + (" " if before.endswith(" ") else ""),
        "blank": plain(m[0]),
        "after": (" " if after.startswith(" ") else "") + plain(after),
        "translation": plain(n["SentenceEnglish"]),
        "credit": plain(n.get("Credits", "")),
        "lang": plain(n.get("Lang", "")),
    }


def score(c: dict, cjk: bool) -> float:
    """Lower is better: content words, mid-length sentences, short meanings."""
    sentence = c["before"] + c["blank"] + c["after"]
    length = len(sentence) if cjk else len(sentence.split())
    ideal = 9 if cjk else 6
    s = abs(length - ideal)
    s += 0 if c["pos"] in CONTENT_POS else 4
    s += max(0, len(c["meaning"]) - 30) / 10
    s += 3 if not c["translation"].endswith((".", "?", "!")) else 0
    s += 3 if c["blank"] != c["word"] else 0  # inflected form in sentence: fine, but less clear
    return s


def pick(cards: list[dict], ranks: list[int] | None) -> list[dict]:
    by_rank = {c["rank"]: c for c in cards}
    if ranks:
        missing = [r for r in ranks if r not in by_rank]
        if missing:
            raise SystemExit(f"No usable card at rank(s) {missing}")
        return [by_rank[r] for r in ranks]
    cjk = any("㐀" <= ch <= "鿿" for c in cards[:50] for ch in c["word"])
    chosen = []
    for lo, hi in BANDS:
        pool = [c for c in cards if lo <= c["rank"] <= hi and c not in chosen]
        if pool:
            chosen.append(min(pool, key=lambda c: (score(c, cjk), c["rank"])))
    return chosen


def sample(cards: list[dict], chosen: list[dict]) -> list[dict]:
    """The study page's free sample: the deck page's cards, then the best of each extra band."""
    cjk = any("㐀" <= ch <= "鿿" for c in cards[:50] for ch in c["word"])
    out = list(chosen[:SAMPLE_CARDS])
    for lo, hi in SAMPLE_BANDS * SAMPLE_CARDS:
        if len(out) >= SAMPLE_CARDS:
            break
        pool = [c for c in cards if lo <= c["rank"] <= hi and c not in out]
        if pool:
            out.append(min(pool, key=lambda c: (score(c, cjk), c["rank"])))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("apkg", type=Path)
    ap.add_argument("slug")
    ap.add_argument("--ranks", help="comma-separated ranks; the first is the top-of-page card")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "previews")
    args = ap.parse_args()

    cards = sorted(filter(None, map(to_card, read_notes(args.apkg))), key=lambda c: c["rank"])
    ranks = [int(r) for r in args.ranks.split(",")] if args.ranks else None
    chosen = pick(cards, ranks)
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"{args.slug}.json"
    out.write_text(json.dumps({"source": args.apkg.name, "cards": chosen, "sample": sample(cards, chosen)}, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    print(f"Wrote {len(chosen)} cards to {out}")
    for c in chosen:
        print(f"  #{c['rank']:>4} {c['word']} ({c['meaning']}): {c['before']}[{c['blank']}]{c['after']} | {c['translation']}")


if __name__ == "__main__":
    main()
