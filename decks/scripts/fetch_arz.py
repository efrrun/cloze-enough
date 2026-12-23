"""Extra openly licensed Egyptian Arabic-English sentences: Tatoeba has only about 1,600.

Writes <CLOZE_FETCH_OUT>/egyptian/sentences.tsv (id, source, text, English, credit) from:
  - SMOL by Google (CC BY 4.0): sentences and short documents translated from English by professionals
  - OLDI Seed, first released as NLLB Seed (CC BY-SA 4.0): sentences from English Wikipedia, translated by professionals
and <CLOZE_FETCH_OUT>/egyptian/gatitos.tsv (English, Egyptian Arabic) from GATITOS by Google (CC BY 4.0), a word list.
Called by fetch_data.py when arz is one of the languages."""
import json, os, re, unicodedata

SMOL = "https://huggingface.co/datasets/google/smol/resolve/main"
OLDI = "https://huggingface.co/datasets/openlanguagedata/oldi_seed/resolve/main/seed"
URLS = {"smolsent.jsonl": f"{SMOL}/smolsent/en_arz.jsonl", "smoldoc.jsonl": f"{SMOL}/smoldoc/en_arz.jsonl",
        "gatitos.jsonl": f"{SMOL}/gatitos/en_arz.jsonl",
        "oldi_arz.jsonl": f"{OLDI}/arz_Arab.jsonl", "oldi_eng.jsonl": f"{OLDI}/eng_Latn.jsonl"}
QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "\u00a0": " "})
SPEAKER = re.compile(r"^[^:.?!،,؟]{1,30}: *")


def clean(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s).translate(QUOTES)).strip()


def split(s):
    return [x for x in re.split(r"(?<=[.!?؟])\s+", s) if x]


def pieces(ar, en):
    """One line of a dialogue or document: without the speaker's name, and sentence by sentence when both sides
    have the same number of sentences ending the same way."""
    a, b = clean(ar), clean(en)
    if SPEAKER.match(a) and SPEAKER.match(b):
        a, b = SPEAKER.sub("", a), SPEAKER.sub("", b)
    x, y = split(a), split(b)
    ends = lambda parts: [p[-1].replace("؟", "?") for p in parts]
    return list(zip(x, y)) if len(x) > 1 and len(x) == len(y) and ends(x) == ends(y) else [(a, b)]


def rows(raw):
    def read(name):
        with open(f"{raw}/{name}", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    for r in read("smolsent.jsonl"):
        yield f"smol-s{r['id']}", "smol", clean(r["trg"]), clean(r["src"]), f"SMOL, sentence {r['id']}"
    for r in read("smoldoc.jsonl"):
        n = 0
        for ar, en in zip(r["trgs"], r["srcs"]):
            for a, b in pieces(ar, en):
                n += 1
                yield f"smol-{r['id']}.{n}", "smol", a, b, f"SMOL, document {r['id'].split('__')[0]}"
    en = {r["id"]: r for r in read("oldi_eng.jsonl")}
    for r in read("oldi_arz.jsonl"):
        yield f"oldi{r['id']}", "oldi", clean(r["text"]), clean(en[r["id"]]["text"]), f"OLDI Seed #{r['id']}"


def fetch(out, download):
    raw = f"{out}/_raw/egyptian"
    for name, url in URLS.items():
        download(url, f"{raw}/{name}")
    os.makedirs(f"{out}/egyptian", exist_ok=True)
    n = 0
    with open(f"{out}/egyptian/sentences.tsv", "w", encoding="utf-8") as f:
        f.write("id\tsource\ttext\tenglish\tcredit\n")
        for row in rows(raw):
            f.write("\t".join(row) + "\n")
            n += 1
    with open(f"{raw}/gatitos.jsonl", encoding="utf-8") as f, open(f"{out}/egyptian/gatitos.tsv", "w", encoding="utf-8") as o:
        for line in f:
            r = json.loads(line)
            for t in r["trgs"]:
                o.write(f"{clean(r['src'])}\t{clean(t)}\n")
    print(f"  Egyptian Arabic: {n} more sentences", flush=True)
