"""Pick the daily sentences shown as tiles on the felt at the top of the home page.

Usage (from website/):
    python scripts/make_daily.py --apkg yue=/tmp/apkg/yue.apkg --apkg ja=/tmp/apkg/jpn.apkg \\
        --apkg ko=/tmp/apkg/kor.apkg --ranks yue=38,68,196,238,262,337,263 \\
        --ranks ja=39,104,157,200,220,251,109 --ranks ko=94,129,233,282,284,348,174

Writes previews/daily.json: one sentence per day, cycling through the languages in turn
(Cantonese, Japanese, Korean, Cantonese, ...). Every sentence must have exactly --tiles
characters (one per tile; spaces and punctuation are not tiles), so the tray never changes
size from day to day. The site picks today's entry by date, with no work in the browser.

It also downloads tiny Noto Serif JP and KR fonts holding only the characters these
sentences and the Japanese and Korean deck pages' sample cards (previews/<slug>.json) use
(static/fonts/noto-serif-{jp,kr}-daily.woff2), so Japanese and Korean tiles get the right
glyphs without shipping whole CJK fonts. Re-run after every rebuild of these decks, as with
make_previews.py. After make_previews.py alone, `python scripts/make_daily.py --fonts-only`
re-cuts the fonts from the files already there.
"""
import argparse
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from make_previews import read_notes, to_card

ROOT = Path(__file__).resolve().parent.parent
PUNCT = set("，。？！、；：「」『』（）…—,.?!～~ ")
LANG_NAMES = {"yue": "Cantonese", "ja": "Japanese", "ko": "Korean"}
FONTS = {"ja": "Noto Serif JP", "ko": "Noto Serif KR"}


def tiles(card: dict) -> int:
    return sum(1 for ch in card["before"] + card["blank"] + card["after"] if ch not in PUNCT)


def fetch_font(family: str, text: str, out: Path) -> None:
    """Save a woff2 of `family` at weight 700 holding only `text`, via the Google Fonts API."""
    q = urllib.parse.urlencode({"family": f"{family}:wght@700", "text": text})
    req = urllib.request.Request(f"https://fonts.googleapis.com/css2?{q}",
                                 headers={"User-Agent": "Mozilla/5.0 Chrome/120"})  # asks for woff2
    css = urllib.request.urlopen(req, timeout=30).read().decode()
    url = re.search(r"url\((https://[^)]+)\)", css).group(1)
    out.write_bytes(urllib.request.urlopen(url, timeout=30).read())
    print(f"Wrote {out.name} ({out.stat().st_size // 1024} KB)")


PREVIEW_SLUGS = {"ja": "japanese-core-2000", "ko": "korean-core-2000"}


def cut_fonts(days: list[dict]) -> None:
    """Cut the Japanese and Korean tile fonts to the characters of the daily sentences plus the deck
    pages' sample cards for those languages."""
    for lang, family in FONTS.items():
        cards = [c for c in days if c["lang"][:2] == lang]
        preview = ROOT / "previews" / f"{PREVIEW_SLUGS[lang]}.json"
        if preview.is_file():
            cards += json.loads(preview.read_text(encoding="utf-8"))["cards"]
        text = "".join(sorted({ch for c in cards for ch in c["before"] + c["blank"] + c["after"] + c.get("word", "")}))
        if text:
            fetch_font(family, text, ROOT / "static" / "fonts" / f"noto-serif-{lang[:2]}-daily.woff2".replace("-ja-", "-jp-").replace("-ko-", "-kr-"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apkg", action="append", help="lang=path, lang one of yue, ja, ko")
    ap.add_argument("--ranks", action="append", help="lang=r1,r2,... in the order to show them")
    ap.add_argument("--fonts-only", action="store_true", help="only re-cut the fonts from previews/ as it is")
    ap.add_argument("--tiles", type=int, default=8)
    ap.add_argument("--no-fonts", action="store_true")
    args = ap.parse_args()
    if args.fonts_only:
        cut_fonts(json.loads((ROOT / "previews" / "daily.json").read_text(encoding="utf-8"))["days"])
        return
    if not (args.apkg and args.ranks):
        ap.error("--apkg and --ranks are needed (or --fonts-only)")

    apkgs = dict(a.split("=", 1) for a in args.apkg)
    picks: dict[str, list[dict]] = {}
    for spec in args.ranks:
        lang, ranks = spec.split("=", 1)
        by_rank = {c["rank"]: c for c in filter(None, map(to_card, read_notes(Path(apkgs[lang]))))}
        chosen = []
        for r in map(int, ranks.split(",")):
            c = by_rank.get(r)
            if not c:
                raise SystemExit(f"{lang}: no usable card at rank {r}")
            if tiles(c) != args.tiles:
                raise SystemExit(f"{lang} #{r}: {tiles(c)} characters, not {args.tiles}")
            chosen.append({**c, "language": LANG_NAMES[lang]})
        picks[lang] = chosen

    n = min(len(v) for v in picks.values())
    days = [picks[lang][i] for i in range(n) for lang in picks]  # interleave the languages
    out = ROOT / "previews" / "daily.json"
    out.write_text(json.dumps({"tiles": args.tiles, "days": days}, ensure_ascii=False, indent=1) + "\n",
                   encoding="utf-8")
    print(f"Wrote {len(days)} days to {out}")
    for c in days:
        print(f"  {c['language']:<9} #{c['rank']:>4} {c['before']}[{c['blank']}]{c['after']} | {c['translation']}")

    if not args.no_fonts:
        cut_fonts(days)


if __name__ == "__main__":
    main()
