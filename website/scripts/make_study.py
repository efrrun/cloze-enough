"""Turn a built deck into the files the online study page uses, and optionally upload them.

Usage (from website/):
    python scripts/make_study.py "path/to/Cloze Enough - Tagalog - Core 2000.apkg" tagalog-core-2000
    python scripts/make_study.py DECK.apkg SLUG --upload      # also send to Cloudflare KV
    python scripts/make_study.py --all BUILD_DIR --upload     # every .apkg under BUILD_DIR that
                                                              # has a catalog entry (the deck build
                                                              # workflow runs this after each build)

Writes build/study/<slug>/:
    ids.json        card ids in study order (rank, then Recognise, Cloze, Write).
                    The server reads only this file.
    cards.json      every note's text plus where its audio sits in the packs.
                    Sent as-is to signed-in owners; the server never parses it.
    audio-<n>.bin   the word and sentence recordings for tier n (ranks 1-500,
                    501-1000, ...), joined end to end. One download per tier.

A card id is "<note guid>/<template number>". Anki keeps note guids stable across
rebuilds, so study progress survives a deck update.

--upload also puts the .apkg itself in KV under its file name (what /download
and My decks serve). It needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID in
the environment (the same token the deploy uses). Never commit these outputs: the
repo is public and they are paid content. build/ is git-ignored.
"""
import argparse
import html
import json
import os
import re
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

VOCAB_MODEL = "Cloze Enough: Vocab"
TIER_SIZE = 500
SOUND = re.compile(r"\[sound:([^\]]+)\]")
KEEP_TAGS = re.compile(r"<(?!/?b>)[^>]*>")  # strip every tag except <b>
KV_TITLE = "cloze-enough-decks"
OUT = Path(__file__).resolve().parent.parent / "build" / "study"


def text(s: str, keep_bold: bool = False) -> str:
    s = (KEEP_TAGS if keep_bold else re.compile(r"<[^>]+>")).sub("", s or "")
    # Plain text. The sentence keeps its <b>...</b> marks around the word; the study
    # page splits on them and inserts every part as text, never as HTML.
    return html.unescape(s).strip()


def read_deck(apkg: Path):
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(apkg) as z:
        name = "collection.anki21" if "collection.anki21" in z.namelist() else "collection.anki2"
        conn = sqlite3.connect(z.extract(name, tmp))
        models = json.loads(conn.execute("SELECT models FROM col").fetchone()[0])
        model = next(m for m in models.values() if m["name"] == VOCAB_MODEL)
        fields = [f["name"] for f in model["flds"]]
        notes = {}
        for nid, guid, flds in conn.execute(
                "SELECT id, guid, flds FROM notes WHERE mid = ?", (int(model["id"]),)):
            notes[nid] = dict(zip(fields, flds.split("\x1f")), guid=guid)
        cards = conn.execute(
            "SELECT nid, ord FROM cards WHERE nid IN (SELECT id FROM notes WHERE mid = ?)",
            (int(model["id"]),)).fetchall()
        conn.close()
        media_map = json.loads(z.read("media"))  # zip member -> file name
        by_name = {v: k for k, v in media_map.items()}
        audio = {}
        for n in notes.values():
            for field in ("WordAudio", "SentenceAudio"):
                for fname in SOUND.findall(n.get(field, "")):
                    if fname in by_name and fname not in audio:
                        audio[fname] = z.read(by_name[fname])
    return notes, cards, audio


def build(apkg: Path, slug: str) -> Path:
    notes, cards, audio = read_deck(apkg)
    ordered = sorted(notes.values(), key=lambda n: int(n["Rank"]))
    index = {n["guid"]: i for i, n in enumerate(ordered)}

    packs: dict[int, bytearray] = {}
    out_notes = []
    for n in ordered:
        rank = int(n["Rank"])
        tier = (rank - 1) // TIER_SIZE + 1
        pack = packs.setdefault(tier, bytearray())

        def place(field):
            names = SOUND.findall(n.get(field, ""))
            if not names or names[0] not in audio:
                return None
            data = audio[names[0]]
            where = [tier, len(pack), len(data)]
            pack.extend(data)
            return where

        out_notes.append({
            "rank": rank,
            "word": text(n["Word"]),
            "reading": text(n.get("Reading", "")),
            "pos": text(n.get("POS", "")),
            "meaning": text(n.get("Meaning", "")),
            "sentence": text(n.get("Sentence", ""), keep_bold=True),
            "english": text(n.get("SentenceEnglish", "")),
            "credit": text(n.get("Credits", "")),
            "lang": text(n.get("Lang", "")),
            "script": text(n.get("WrapClass", "")),
            "word_audio": place("WordAudio"),
            "sentence_audio": place("SentenceAudio"),
        })

    guid_of = {nid: n["guid"] for nid, n in notes.items()}
    card_rows = sorted(((index[guid_of[nid]], ord_) for nid, ord_ in cards))
    ids = [f"{ordered[i]['guid']}/{ord_}" for i, ord_ in card_rows]

    out = OUT / slug
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("audio-*.bin"):
        old.unlink()
    (out / "ids.json").write_text(json.dumps({"source": apkg.name, "ids": ids}), encoding="utf-8")
    (out / "cards.json").write_text(json.dumps({
        "source": apkg.name,
        "notes": out_notes,
        # [card id, note index, template] with template 0 Recognise, 1 Cloze, 2 Write.
        "cards": [[cid, i, o] for cid, (i, o) in zip(ids, card_rows)],
        "tiers": sorted(packs),
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for tier, data in packs.items():
        (out / f"audio-{tier}.bin").write_bytes(bytes(data))
    size = sum(p.stat().st_size for p in out.iterdir())
    print(f"Wrote {out}: {len(out_notes)} notes, {len(ids)} cards, "
          f"{len(audio)} recordings, {size / 1e6:.1f} MB")
    return out


def kv_put(namespace: str, key: str, data: bytes) -> None:
    from urllib.parse import quote

    account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    url = (f"https://api.cloudflare.com/client/v4/accounts/{account}/storage/kv/namespaces/"
           f"{namespace}/values/{quote(key, safe='')}")
    req = urllib.request.Request(url, data=data, method="PUT", headers={
        "Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}",
        "Content-Type": "application/octet-stream"})
    with urllib.request.urlopen(req, timeout=300) as r:
        if not json.load(r).get("success"):
            sys.exit(f"KV upload of {key} failed")
    print(f"  uploaded {key} ({len(data) / 1e6:.1f} MB)")


def kv_namespace() -> str:
    account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    req = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{account}/storage/kv/namespaces?per_page=100",
        headers={"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        found = [n["id"] for n in json.load(r)["result"] if n["title"] == KV_TITLE]
    if not found:
        sys.exit(f"No KV namespace called {KV_TITLE}; deploy the site once first.")
    return found[0]


KV_MAX = 25 * 1024 * 1024  # Workers KV's largest value


def upload(ns: str, apkg: Path, slug: str, out: Path) -> None:
    # The deck file first, then audio, then the card lists last, so the study
    # page never sees card lists that point at audio that isn't there yet.
    data = apkg.read_bytes()
    if len(data) > KV_MAX:
        print(f"  skipped {apkg.name}: {len(data) / 1e6:.1f} MB is over KV's 25 MiB limit")
    else:
        kv_put(ns, apkg.name, data)
    for f in sorted(out.glob("audio-*.bin")):
        kv_put(ns, f"study/{slug}/{f.name}", f.read_bytes())
    for name in ("cards.json", "ids.json"):
        kv_put(ns, f"study/{slug}/{name}", (out / name).read_bytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("apkg", type=Path, nargs="?")
    ap.add_argument("slug", nargs="?")
    ap.add_argument("--all", type=Path, metavar="BUILD_DIR", help="every catalog deck found under BUILD_DIR")
    ap.add_argument("--upload", action="store_true", help="upload the study files and the .apkg to KV")
    args = ap.parse_args()
    catalog = json.loads((Path(__file__).resolve().parent.parent / "catalog.json").read_text(encoding="utf-8"))
    by_file = {p["file"]: p["slug"] for p in catalog["products"]}

    if args.all:
        jobs = [(f, by_file[f.name]) for f in sorted(args.all.rglob("*.apkg")) if f.name in by_file]
        if not jobs:
            print(f"No catalog decks under {args.all}; nothing to do.")
            return
    else:
        if not args.apkg or not args.slug:
            ap.error("give DECK.apkg and SLUG, or --all BUILD_DIR")
        product = next((p for p in catalog["products"] if p["slug"] == args.slug), None)
        if product is None:
            sys.exit(f"No deck with slug {args.slug} in catalog.json")
        if product["file"] != args.apkg.name:
            sys.exit(f"File name {args.apkg.name!r} doesn't match the catalog's {product['file']!r}")
        jobs = [(args.apkg, args.slug)]

    ns = None
    if args.upload:
        if not (os.environ.get("CLOUDFLARE_API_TOKEN") and os.environ.get("CLOUDFLARE_ACCOUNT_ID")):
            if args.all:
                print("No Cloudflare credentials; skipping the upload.")
                return
            sys.exit("Set CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID to upload.")
        ns = kv_namespace()
    for apkg, slug in jobs:
        out = build(apkg, slug)
        if ns:
            upload(ns, apkg, slug, out)
    if ns:
        print("Done. The site picks up new cards within 10 minutes.")


if __name__ == "__main__":
    main()
