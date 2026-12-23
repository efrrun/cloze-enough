"""Extra openly licensed Arabic-English sentences: Global Voices news stories, via OPUS (CC BY 3.0). Tatoeba is mostly
everyday talk about a few invented people, so news text balances the word counts.

Writes <CLOZE_FETCH_OUT>/arabic/sentences.tsv (id, source, text, English, credit, link).
Called by fetch_data.py when ara is one of the languages."""
import os, re, zipfile
from fetch_swh import clean

URL = "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/moses/ar-en.txt.zip"


def story_url(doc):
    """'ar/2007_03_06_7_.xml.gz' is ar.globalvoices.org/2007/03/06/7/"""
    m = re.match(r"ar/(\d{4})_(\d\d)_(?:(\d\d)_)?(.*?)_?\.xml", doc)
    slug = re.sub(r"_([0-9a-f]{2})(?=_|%|$)", r"%\1", m.group(4))
    return "ar.globalvoices.org/" + "/".join(x for x in (m.group(1), m.group(2), m.group(3), slug) if x) + "/"


def global_voices(raw):
    with zipfile.ZipFile(f"{raw}/gv-ar.zip") as z:
        read = lambda ext: z.read(f"GlobalVoices.ar-en.{ext}").decode("utf-8").split("\n")
        docs, doc = [], ""
        for line in read("xml"):
            m = re.search(r'fromDoc="([^"]+)"', line)
            if m:
                doc = story_url(m.group(1))
            if "</linkGrp>" in line or "<link " in line or ("<linkGrp" in line and "/>" in line):
                docs.append(doc)          # each story ends with an empty line, also a story without sentences
        ar, en = read("ar"), read("en")
    if len(docs) != len(ar) - 1:
        raise RuntimeError(f"Global Voices: {len(docs)} links but {len(ar) - 1} lines")
    for i, (doc, a, b) in enumerate(zip(docs, ar, en), 1):
        if a.strip():
            yield f"gv{i}", "gv", clean(a), clean(b), f"Global Voices: {doc}", "https://" + doc


def fetch(out, download):
    download(URL, f"{out}/_raw/gv-ar.zip")
    os.makedirs(f"{out}/arabic", exist_ok=True)
    n = 0
    with open(f"{out}/arabic/sentences.tsv.part", "w", encoding="utf-8") as f:
        f.write("id\tsource\ttext\tenglish\tcredit\tlink\n")
        for row in global_voices(f"{out}/_raw"):
            f.write("\t".join(row) + "\n")
            n += 1
    os.replace(f"{out}/arabic/sentences.tsv.part", f"{out}/arabic/sentences.tsv")
    return n
