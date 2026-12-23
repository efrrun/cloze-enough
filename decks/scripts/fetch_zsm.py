"""Extra openly licensed Malay-English sentences: Tatoeba has only about 4,000 translated ones for Malay.

Writes <CLOZE_FETCH_OUT>/malay/sentences.tsv (id, source, text, English, credit, link) from:
  - Wikipedia articles translated from English, via OPUS wikimedia (CC BY-SA 4.0), short complete sentences only
  - TICO-19 (CC0): health information and phrases used at a clinic
  - MASSIVE 1.1 by Amazon (CC BY 4.0): voice-assistant requests, English kept only where every reviewer approved the Malay
and malay/subtitles.txt, a word count of film subtitles (FrequencyWords, CC BY-SA 4.0), for frequencies only.
Called by fetch_data.py when zsm is one of the languages."""
import json, os, re, tarfile, zipfile
from fetch_swh import clean

URLS = {
    "wikimedia-ms.zip": "https://object.pouta.csc.fi/OPUS-wikimedia/v20230407/moses/en-ms.txt.zip",
    "tico-ms.zip": "https://object.pouta.csc.fi/OPUS-tico-19/v2020-10-28/moses/en-ms.txt.zip",
    "massive.tar.gz": "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz",
    "ms_full.txt": "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/ms/ms_full.txt",
}


def opus(path, name):
    with zipfile.ZipFile(path) as z:
        ms, en = (z.read(f"{name}.en-ms.{x}").decode("utf-8").split("\n") for x in ("ms", "en"))
    seen = set()
    for i, (a, b) in enumerate(zip(ms, en), 1):
        a, b = clean(a), clean(b)
        if a and a not in seen:
            seen.add(a)
            yield i, a, b


def wikipedia(raw):
    for i, a, b in opus(f"{raw}/wikimedia-ms.zip", "wikimedia"):
        n, m = len(a.split()), len(b.split())
        if not 4 <= n <= 16 or not re.match(r"[A-Z].*[a-z][.?!]$", a) or not re.match(r"[A-Z].*[a-z][.?!]$", b):
            continue
        if re.search(r"[^\x20-\x7e]|[@#\[\]()|/:;*_\"]|\d{3}|[.?!] ", a + b) or not 0.6 <= m / n <= 1.8:
            continue
        yield f"w{i}", "wiki", a, b, f"Wikipedia, OPUS wikimedia #{i}", "https://ms.wikipedia.org"


def tico(raw):
    for i, a, b in opus(f"{raw}/tico-ms.zip", "tico-19"):
        if len(a.split()) <= 25:
            yield f"h{i}", "tico", a, b, f"TICO-19 #{i}", "https://tico-19.github.io"


def massive(raw):
    with tarfile.open(f"{raw}/massive.tar.gz") as t:
        read = lambda L: [json.loads(x) for x in t.extractfile(f"1.1/data/{L}.jsonl").read().decode("utf-8").splitlines()]
        en = {r["id"]: r["utt"] for r in read("en-US")}
        for r in read("ms-MY"):
            js = r.get("judgments") or []
            good = len(js) >= 3 and all(j["grammar_score"] == 4 and j["intent_score"] == 1 and j["spelling_score"] == 2
                                        and j["language_identification"] == "target" for j in js)
            local = any("localization" in s["method"] for s in r.get("slot_method", []))   # names swapped for local ones
            yield f"m{r['id']}", "massive", clean(r["utt"]), clean(en[r["id"]]) if good and not local else "", \
                f"MASSIVE #{r['id']}", "https://github.com/alexa/massive"


def fetch(out, download):
    raw = f"{out}/_raw"
    for name, url in URLS.items():
        download(url, f"{raw}/{name}")
    os.makedirs(f"{out}/malay", exist_ok=True)
    n = {}
    with open(f"{out}/malay/sentences.tsv.part", "w", encoding="utf-8") as f:
        f.write("id\tsource\ttext\tenglish\tcredit\tlink\n")
        for fn in (wikipedia, tico, massive):
            for row in fn(raw):
                f.write("\t".join(row) + "\n")
                n[row[1]] = n.get(row[1], 0) + 1
    with open(f"{raw}/ms_full.txt", encoding="utf-8") as a, open(f"{out}/malay/subtitles.txt", "w", encoding="utf-8") as b:
        b.write(a.read())
    os.replace(f"{out}/malay/sentences.tsv.part", f"{out}/malay/sentences.tsv")
    return n
