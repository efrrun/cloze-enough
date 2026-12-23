"""Turn a built deck's CREDITS_AND_LICENCE.txt into the sources table on its pages.

Usage (from website/):
    python scripts/make_credits.py path/to/CREDITS_AND_LICENCE.txt tagalog-core-2000

The deck pipeline writes CREDITS_AND_LICENCE.txt next to every deck it builds (in Drive:
"Deck builds/out/<code>/"). This writes credits/<slug>.json, which the deck page and the
study page show as "Sources and credits". Run it for every new deck and after each rebuild.

Only totals per person go in the file, never the recordings' file names: together those
would give away the deck's word list, and this repo is public.
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path

SOURCE = re.compile(r"- (?P<what>.+?): (?P<name>.+) <(?P<url>https?://[^>]+)> \((?P<licence>.+)\)")
RECORDING = re.compile(r"- (?P<who>.*) \((?P<licence>[^()]+)\), "
                       r"(?P<where>sentence recordings on Tatoeba|Wikimedia Commons, File:.+)")

# Which rows a source belongs in, from the pipeline's description of what it was used for.
# A description that matches nothing gets a row of its own, so new kinds of source still show.
PARTS = [
    (r"frequenc", "Word choice and order"),
    (r"meaning", "Meanings"),
    (r"parts? of speech", "Parts of speech"),
    (r"\bIPA\b", "Pronunciation (IPA)"),
    (r"pinyin", "Pinyin"),
    (r"jyutping", "Jyutping"),
    (r"kana reading", "Kana readings"),
    (r"example sentences", "Example sentences and translations"),
    (r"segmentation", "Splitting sentences into words"),
    (r"to simplified conversion", "Simplified characters"),
]
ORDER = [part for _, part in PARTS]
UNNAMED = {"", "unknown", "own work", "myself", "recorded myself", "[1]"}


def licence_url(name: str) -> str:
    """The licence's own page, or "" for public domain and anything not recognised."""
    if m := re.fullmatch(r"CC (BY(?:-SA)?) (\d\.\d)(?: ([a-z]{2}))?", name, re.I):
        port = f"{m[3].lower()}/" if m[3] else ""
        return f"https://creativecommons.org/licenses/{m[1].lower()}/{m[2]}/{port}"
    return {
        "CC0": "https://creativecommons.org/publicdomain/zero/1.0/",
        "CC0 1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
        "Apache 2.0": "https://www.apache.org/licenses/LICENSE-2.0",
        "MIT": "https://opensource.org/license/mit",
    }.get(name, "")


def licence(name: str) -> dict:
    name = re.sub(r"(?<=\d )[a-z]{2}$", lambda m: m[0].upper(), name)  # "2.0 fr" and "2.0 FR" are one licence
    return {"name": name, "url": licence_url(name)}


def person(who: str) -> str:
    """The name in a Wikimedia Commons author field, without the wording around it."""
    if m := re.fullmatch(r"Speaker: (.+) Recorder: (.+)", who):
        return m[1] if m[1] == m[2] else f"{m[1]} (recorded by {m[2]})"
    if m := re.fullmatch(r"No machine-readable author provided\. (.+) assumed \(based on copyright claims\)\.", who):
        who = m[1]
    who = re.sub(r"\s+(?=[.,;)])|(?<=\()\s+", "", who)  # "Project ." and "( Project )", left over from links
    who = re.sub(r"^([Rr]ecorded by |User:|eigen opname\. |Audio sample provided by |https?://\S+:)", "", who)
    who = re.sub(r"(~commonswiki| \(Wikimedia Commons user\)| at English Wikipedia| \[1\]| \d\d:\d\d, .+ \(UTC\)|(?<=Project)\.)$", "", who)
    return "" if who.lower() in UNNAMED or who.lower().startswith("myself ") else who


def parse(text: str) -> dict:
    sources, _, rest = text.partition("\nSOURCES\n")[2].partition("\nAUDIO RECORDINGS\n")
    rows: dict[str, list] = {}
    for line in filter(lambda s: s.startswith("- "), sources.splitlines()):
        m = SOURCE.fullmatch(line)
        if not m:
            raise ValueError(f"Can't read this source line: {line}")
        source = {"name": m["name"], "url": m["url"], "licence": licence(m["licence"])}
        for part in [p for pattern, p in PARTS if re.search(pattern, m["what"], re.I)] or [m["what"]]:
            rows.setdefault(part, []).append(source)

    count, licences, names, spoken = Counter(), {}, {}, []
    word_licences = Counter()
    for line in filter(lambda s: s.startswith("- "), rest.splitlines()):
        m = RECORDING.fullmatch(line)
        if not m:
            raise ValueError(f"Can't read this recording line: {line}")
        lic = licence(m["licence"])
        if m["where"].startswith("sentence"):
            spoken.append({"name": m["who"], "licence": lic})
            continue
        name = person(m["who"])
        key = name.casefold()  # "Joni" and "joni" are one person
        names.setdefault(key, name)
        count[key] += 1
        word_licences[lic["name"]] += 1
        licences.setdefault(key, Counter())[lic["name"]] += 1
    people = [{"name": names[k], "count": n, "licences": [x for x, _ in licences[k].most_common()]}
              for k, n in sorted(count.items(), key=lambda kv: (kv[0] == "", -kv[1], kv[0]))]
    return {
        "rows": [{"part": p, "sources": rows[p]}
                 for p in sorted(rows, key=lambda p: ORDER.index(p) if p in ORDER else len(ORDER))],
        "own_meanings": "written by Cloze Enough" in text,
        "word_audio": {"count": sum(count.values()), "people": people,
                       "licences": [licence(x) for x, _ in word_licences.most_common()]},
        "sentence_audio": spoken,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("credits", type=Path, help="the deck's CREDITS_AND_LICENCE.txt")
    ap.add_argument("slug", help="the deck's slug in catalog.json")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "credits")
    args = ap.parse_args()
    data = parse(args.credits.read_text(encoding="utf-8"))
    if not data["rows"]:
        ap.error(f"no sources found in {args.credits}")
    args.out.mkdir(exist_ok=True)
    out = args.out / f"{args.slug}.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{out}: {', '.join(r['part'] for r in data['rows'])}; {data['word_audio']['count']} word recordings "
          f"by {len(data['word_audio']['people'])}, sentences read by {len(data['sentence_audio'])}")


if __name__ == "__main__":
    main()
