"""Take the deck pages' screenshots in the real Anki desktop app.

Usage (from website/, Linux, in a virtualenv with `aqt[qt6]` and `genanki` installed):
    xvfb-run -s "-screen 0 1600x1600x24" python scripts/anki_shots.py DECK.apkg SLUG
    xvfb-run ... python scripts/anki_shots.py --word-list word_list.csv SLUG

It imports the deck into a throwaway Anki profile, opens Anki's own main window and saves three pictures to
static/shots/: <slug>-decks.webp (the deck list), <slug>-question.webp and <slug>-answer.webp (one Cloze card
before and after the answer). The card is one of the public sample cards in previews/<slug>.json (run
make_previews.py first), so no paid content reaches this public repo. Nothing is drawn or retouched: the
pictures are what Anki shows.

--word-list is for builds too big to download (over 10 MB, the Drive connector's limit): the deck is put back
together from the same build's word_list.csv with the deck pipeline's own code. Its recordings are silent
stand-ins, there only so that Anki shows its play button where the real card has one.

Fonts matter: install Noto Sans, Noto Sans CJK and Noto Sans HK (fonts-noto-core, fonts-noto-cjk, and
"Noto Sans HK" from Google Fonts for Hong Kong glyph forms) or the script's glyphs will be wrong.
"""
import argparse
import csv
import html
import json
import os
import re
import sys
import tempfile
from pathlib import Path

WEBSITE = Path(__file__).resolve().parent.parent
PIPELINE = WEBSITE.parent / "decks" / "pipeline"
CARD_SIZE = (460, 680)  # Anki's window for the cards, in CSS pixels; pictures are saved at twice that
DECKS_SIZE = (620, 680)  # and for the deck list, wide enough for the full tier names


def rebuild(word_list: Path, product: dict, preview: dict, tmp: Path) -> Path:
    """Build an .apkg from a build's word_list.csv, with the sample cards' credits from the preview file."""
    os.environ["CLOZE_OUT"] = str(tmp)
    sys.path.insert(0, str(PIPELINE))
    import brand
    import common

    lang = preview["cards"][0]["lang"]
    template = ("Han characters" if lang.startswith("zh") else "Japanese" if lang == "ja"
                else "Hangul" if lang == "ko" else "Alphabet")
    samples = {c["rank"]: c for c in preview["cards"]}
    silent = tmp / "silent.mp3"
    silent.write_bytes(b"\xff\xfb\x90\x00" + bytes(413))
    clip = {"path": str(silent)}
    entries = []
    with open(word_list, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            rank, e = int(r["Rank"]), html.escape
            entry = {"rank": rank, "key": f"{rank}|{r['Word']}", "word": r["Word"], "reading": r["Reading"],
                     "pos": r["POS"], "meaning": r["Meaning"], "sentence": e(r["Sentence"], False),
                     "cloze": e(r["Sentence"], False), "sentence_en": r["English"],
                     "word_audio": clip if r["Word audio"] else None, "sent_audio": clip if r["Sentence audio"] else None}
            c = samples.get(rank)
            if c:
                if (c["word"], c["before"] + c["blank"] + c["after"], c["meaning"]) != (r["Word"], r["Sentence"], r["Meaning"]):
                    print(f"  sample card #{rank} {c['word']} is not from this build")
                else:
                    before, blank, after = (e(c[k], False) for k in ("before", "blank", "after"))
                    entry |= {"sentence": f"{before}<b>{blank}</b>{after}", "credit": c["credit"],
                              "cloze": f'{before}<span class="blank">{blank}</span>{after}'}
            entries.append(entry)
    title = brand.deck_title(product["language"], product["product"])
    file = brand.file_name(product["language"], product["product"])
    common.build_deck({"code": "shots", "name": product["language"], "title": title, "template": template, "file": file,
                       "bcp47": lang, "size": len(entries)}, entries, "", "")
    return next(tmp.rglob("*.apkg"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("apkg", type=Path, nargs="?")
    ap.add_argument("slug")
    ap.add_argument("--word-list", type=Path)
    ap.add_argument("--rank", type=int, help="sample card to show (default: the first with a recording, else the first)")
    ap.add_argument("--out", type=Path, default=WEBSITE / "static" / "shots")
    args = ap.parse_args()
    if not args.apkg and not args.word_list:
        ap.error("give an .apkg or --word-list")
    product = next(p for p in json.loads((WEBSITE / "catalog.json").read_text("utf-8"))["products"] if p["slug"] == args.slug)
    preview = json.loads((WEBSITE / "previews" / f"{args.slug}.json").read_text("utf-8"))
    tmp = Path(tempfile.mkdtemp(prefix="anki-shots-"))
    apkg = args.apkg or rebuild(args.word_list, product, preview, tmp)

    os.environ.update(QTWEBENGINE_DISABLE_SANDBOX="1", LANG="en_US.UTF-8",
                      LOGNAME=tmp.name)  # Anki allows one copy per user name; this lets several decks run at once
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
    from anki.collection import Collection, ImportAnkiPackageRequest
    from anki.consts import QUEUE_TYPE_NEW

    base = tmp / "anki"
    (base / "User 1").mkdir(parents=True)
    col = Collection(str(base / "User 1" / "collection.anki2"))
    col.import_anki_package(ImportAnkiPackageRequest(package_path=str(apkg)))

    def note_of(c):
        ids = [n for n in col.find_notes(f'Rank:{c["rank"]} "note:Cloze Enough: Vocab"')]
        n = col.get_note(ids[0]) if ids else None
        same = n and re.sub(r"<[^>]+>", "", html.unescape(n["Sentence"])).replace("\xa0", " ") == c["before"] + c["blank"] + c["after"]
        return n if same else None

    notes = [n for c in preview["cards"] if (not args.rank or c["rank"] == args.rank) and (n := note_of(c))]
    if not notes:
        raise SystemExit("None of the sample cards is in this deck: re-run make_previews.py")
    note = next((n for n in notes if n["WordAudio"] or n["SentenceAudio"]), notes[0])
    cloze = note.cards()[1]
    # Put the sample's Cloze card first in its tier's queue.
    conf = col.decks.config_dict_for_deck_id(cloze.did)
    conf["new"]["order"] = 1
    conf["newGatherPriority"], conf["newSortOrder"], conf["autoplay"] = 1, 1, False
    col.decks.update_config(conf)
    cloze.due, cloze.queue = -1, QUEUE_TYPE_NEW
    col.update_card(cloze)
    for d in col.decks.all_names_and_ids():  # open the deck in the list, so the tiers show
        deck = col.decks.get(d.id)
        deck["collapsed"] = False
        col.decks.save(deck)
    col.close()

    # Skip Anki's first-run questions (language, profile, update check).
    from aqt.profiles import ProfileManager
    pm = ProfileManager(base)
    pm.setupMeta()
    pm.setLang("en_US")
    pm.meta.update(firstRun=False, updates=False, check_for_updates=False)
    if "User 1" not in pm.profiles():
        pm.create("User 1")
    pm.load("User 1")
    pm.setUiScale(2)
    pm.save()
    pm.db.close()

    import aqt
    from PIL import Image
    from aqt.qt import QTimer
    from aqt.theme import Theme

    args.out.mkdir(parents=True, exist_ok=True)

    def shot(name):
        mw = aqt.mw
        png = tmp / f"{name}.png"
        mw.screen().grabWindow(mw.winId()).save(str(png))
        im = Image.open(png).convert("RGB")
        im.save(args.out / f"{args.slug}-{name}.webp", lossless=True, method=6)
        print(f"  {args.slug}-{name}.webp {im.size}")

    def review():
        aqt.mw.resize(*CARD_SIZE)
        aqt.mw.col.decks.select(cloze.did)
        aqt.mw.moveToState("review")

    def check_card():
        if aqt.mw.reviewer.card.id != cloze.id:
            print("  wrong card on screen", file=sys.stderr)
            os._exit(1)
        shot("question")

    def start():
        mw = aqt.mw
        mw.set_theme(Theme.LIGHT)
        mw.resize(*DECKS_SIZE)
        mw.move(0, 0)
        mw.moveToState("deckBrowser")

    steps = [(4000, start), (3000, lambda: shot("decks")), (200, review), (3000, check_card),
             (200, lambda: aqt.mw.reviewer._showAnswer()), (2500, lambda: shot("answer")), (200, lambda: os._exit(0))]
    app = aqt._run(["anki", "-b", str(base), "-p", "User 1"], exec=False)
    at = 0
    for wait, step in steps:
        at += wait
        QTimer.singleShot(at, step)
    app.exec()


if __name__ == "__main__":
    main()
