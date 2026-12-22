"""Extra openly licensed Bengali-English sentences: Tatoeba has example sentences for about 1,500 of the deck's words.

Writes <CLOZE_FETCH_OUT>/bengali/sentences.tsv (id, source, text, English, credit, link) from:
  - Global Voices news stories, via OPUS (CC BY 3.0)
  - MASSIVE 1.1 by Amazon (CC BY 4.0): voice-assistant requests, English kept only where every reviewer approved the Bengali
Called by fetch_data.py when ben is one of the languages."""
import json, os, re, tarfile, zipfile
from fetch_swh import clean

URLS = {
    "gv-bn.zip": "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/moses/bn-en.txt.zip",
    "massive.tar.gz": "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz",
}


def story_url(doc):
    """'bn/2007_03_06_7_.xml.gz' is bn.globalvoices.org/2007/03/06/7/"""
    m = re.match(r"bn/(\d{4})_(\d\d)_(?:(\d\d)_)?(.*?)_?\.xml", doc)
    slug = re.sub(r"_([0-9a-f]{2})(?=_|%|$)", r"%\1", m.group(4))
    return "bn.globalvoices.org/" + "/".join(x for x in (m.group(1), m.group(2), m.group(3), slug) if x) + "/"


def global_voices(raw):
    with zipfile.ZipFile(f"{raw}/gv-bn.zip") as z:
        read = lambda ext: z.read(f"GlobalVoices.bn-en.{ext}").decode("utf-8").split("\n")
        docs, doc = [], ""
        for line in read("xml"):
            m = re.search(r'fromDoc="([^"]+)"', line)
            if m:
                doc = story_url(m.group(1))
            if "</linkGrp>" in line or "<link " in line or ("<linkGrp" in line and "/>" in line):
                docs.append(doc)          # each story ends with an empty line, also a story without sentences
        bn, en = read("bn"), read("en")
    if len(docs) != len(bn) - 1:
        raise RuntimeError(f"Global Voices: {len(docs)} links but {len(bn) - 1} lines")
    for i, (doc, a, b) in enumerate(zip(docs, bn, en), 1):
        if a.strip():
            yield f"gv{i}", "gv", clean(a), clean(b), f"Global Voices: {doc}", "https://" + doc


def massive(raw):
    with tarfile.open(f"{raw}/massive.tar.gz") as t:
        read = lambda L: [json.loads(x) for x in t.extractfile(f"1.1/data/{L}.jsonl").read().decode("utf-8").splitlines()]
        en = {r["id"]: r["utt"] for r in read("en-US")}
        for r in read("bn-BD"):
            js = r.get("judgments") or []
            good = len(js) >= 3 and all(j["grammar_score"] == 4 and j["intent_score"] == 1 and j["spelling_score"] == 2
                                        and j["language_identification"] == "target" for j in js)
            local = any(s["method"] == "localization" for s in r.get("slot_method", []))   # names swapped for local ones
            yield f"m{r['id']}", "massive", clean(r["utt"]), clean(en[r["id"]]) if good and not local else "", \
                f"MASSIVE #{r['id']}", "https://github.com/alexa/massive"


def fetch(out, download):
    raw = f"{out}/_raw"
    for name, url in URLS.items():
        download(url, f"{raw}/{name}")
    os.makedirs(f"{out}/bengali", exist_ok=True)
    n = {}
    with open(f"{out}/bengali/sentences.tsv.part", "w", encoding="utf-8") as f:
        f.write("id\tsource\ttext\tenglish\tcredit\tlink\n")
        for fn in (global_voices, massive):
            for row in fn(raw):
                f.write("\t".join(row) + "\n")
                n[row[1]] = n.get(row[1], 0) + 1
    os.replace(f"{out}/bengali/sentences.tsv.part", f"{out}/bengali/sentences.tsv")
    return n
