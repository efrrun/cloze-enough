"""Get a built deck ready for the online study page, and optionally upload it.

Usage (from website/):
    python scripts/make_study.py "path/to/Cloze Enough - Tagalog - Core 2000.apkg" tagalog-core-2000
    python scripts/make_study.py DECK.apkg SLUG --upload      # also send to Cloudflare KV
    python scripts/make_study.py --all BUILD_DIR --upload     # every .apkg under BUILD_DIR that
                                                              # has a catalog entry (the deck build
                                                              # workflow runs this after each build)

The study page reads the .apkg itself, in the browser (static/apkg.js): card text
from its database, audio sliced out of the file as it plays. The server only
schedules, so all it needs is one small file, build/study/<slug>/ids.json:
    ids       card ids in study order (rank, then Recognise, Cloze, Write)
    version   the first 16 hex digits of the .apkg's SHA-256; browsers keep their
              copy of the deck until this changes
    bytes     the .apkg's size, for the page's download progress

A card id is "<note guid>/<template number>". Anki keeps note guids stable across
rebuilds, so study progress survives a deck update.

--upload puts the .apkg in KV under its file name (what the study page, /download
and Your decks serve), then study/<slug>/ids.json. It needs CLOUDFLARE_API_TOKEN
and CLOUDFLARE_ACCOUNT_ID in the environment (the same token the deploy uses).
Never commit these outputs: the repo is public and they are paid content.
build/ is git-ignored.
"""
import argparse
import hashlib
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
SOUND = re.compile(r"\[sound:([^\]]+)\]")
KV_TITLE = "cloze-enough-decks"
OUT = Path(__file__).resolve().parent.parent / "build" / "study"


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
    guid_of = {nid: n["guid"] for nid, n in notes.items()}
    card_rows = sorted(((index[guid_of[nid]], ord_) for nid, ord_ in cards))
    ids = [f"{ordered[i]['guid']}/{ord_}" for i, ord_ in card_rows]

    data = apkg.read_bytes()
    out = OUT / slug
    out.mkdir(parents=True, exist_ok=True)
    for old in [*out.glob("audio-*.bin"), out / "cards.json"]:  # from before the page read the .apkg
        old.unlink(missing_ok=True)
    (out / "ids.json").write_text(json.dumps({
        "source": apkg.name,
        "version": hashlib.sha256(data).hexdigest()[:16],
        "bytes": len(data),
        "ids": ids,
    }), encoding="utf-8")
    print(f"Wrote {out}: {len(ordered)} notes, {len(ids)} cards, {len(audio)} recordings "
          f"in a {len(data) / 1e6:.1f} MB deck")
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
    # The deck file first, then ids.json, so the study page never sees a version
    # whose deck file isn't there yet.
    data = apkg.read_bytes()
    if len(data) > KV_MAX:
        print(f"  skipped {apkg.name}: {len(data) / 1e6:.1f} MB is over KV's 25 MiB limit, "
              "so it can't be studied online")
        return
    kv_put(ns, apkg.name, data)
    kv_put(ns, f"study/{slug}/ids.json", (out / "ids.json").read_bytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("apkg", type=Path, nargs="?")
    ap.add_argument("slug", nargs="?")
    ap.add_argument("--all", type=Path, metavar="BUILD_DIR", help="every catalog deck found under BUILD_DIR")
    ap.add_argument("--upload", action="store_true", help="upload the .apkg and ids.json to KV")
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
