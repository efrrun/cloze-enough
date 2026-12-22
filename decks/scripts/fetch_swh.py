"""Extra openly licensed Swahili-English sentences, because Tatoeba alone covers only about 1,200 words.

Writes <CLOZE_FETCH_OUT>/swahili/sentences.tsv (id, source, text, English, credit, link) from:
  - African Storybook stories, via github.com/global-asp/asp-source (only stories marked CC BY in both languages)
  - Global Voices news stories, via OPUS (CC BY 3.0)
  - MASSIVE 1.1 by Amazon (CC BY 4.0): voice-assistant requests, only those every reviewer rated as good Swahili
Called by fetch_data.py when swh is one of the languages."""
import glob, json, os, re, subprocess, tarfile, unicodedata, zipfile

ASP_REPO, ASP_COMMIT = "https://github.com/global-asp/asp-source", "b5c3d5b2266ad936e5f20fa878e839b32b02b4ba"
URLS = {
    "gv.zip": "https://object.pouta.csc.fi/OPUS-GlobalVoices/v2018q4/moses/en-sw.txt.zip",
    "massive.tar.gz": "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz",
}
QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "\u00a0": " "})


def clean(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s).translate(QUOTES)).strip()


def split_sentences(page):
    return [x.strip() for x in re.split(r"(?<=[.!?])\"?\s+(?=[\"A-Z])", page) if x.strip()]


def storybooks(raw):
    """Stories are aligned page by page; a page counts only if both languages have the same number of sentences."""
    stories = {"sw": {}, "en": {}}
    if not os.path.isdir(f"{raw}/asp/sw"):
        subprocess.run(["git", "init", "-q", f"{raw}/asp"], check=True)
        subprocess.run(["git", "-C", f"{raw}/asp", "fetch", "-q", "--depth", "1", ASP_REPO, ASP_COMMIT], check=True)
        subprocess.run(["git", "-C", f"{raw}/asp", "checkout", "-q", ASP_COMMIT], check=True)
    for lang in stories:
        for path in glob.glob(f"{raw}/asp/{lang}/[0-9][0-9][0-9][0-9]_*.md"):
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if re.search(r"^\* *License: *\[CC-BY\] *$", text, re.M):
                stories[lang][os.path.basename(path)[:4]] = text
    for num in sorted(set(stories["sw"]) & set(stories["en"])):
        sw, en = stories["sw"][num], stories["en"][num]
        title = clean(sw.split("\n", 1)[0].lstrip("# "))
        info = dict(re.findall(r"^\* *(Text|Translation): *(.+?) *$", sw, re.M))
        who = info.get("Text", "") + (f", tr. {info['Translation']}" if info.get("Translation") else "")
        pages = [[clean(p) for p in re.split(r"^##\s*$", x, flags=re.M)[1:-1]] for x in (sw, en)]
        if len(pages[0]) != len(pages[1]):
            continue
        k = 0
        for a, b in zip(*pages):
            a, b = split_sentences(a), split_sentences(b)
            for x, y in zip(a, b):
                k += 1
                yield f"asp{num}.{k}", "asp", x, y if len(a) == len(b) else "", f"African Storybook: {title} ({who})", \
                    "https://www.africanstorybook.org"


def global_voices(raw):
    with zipfile.ZipFile(f"{raw}/gv.zip") as z:
        read = lambda ext: z.read(f"GlobalVoices.en-sw.{ext}").decode("utf-8").split("\n")
        docs, doc = [], ""
        for line in read("xml"):
            m = re.search(r'toDoc="sw/(\d{4})_(\d\d)_(.*?)_?\.xml', line)
            if m:
                slug = re.sub(r"_([0-9a-f]{2})", r"%\1", m.group(3))
                doc = f"{m.group(1)}/{m.group(2)}/{slug}/"
            if "</linkGrp>" in line or ("<linkGrp" in line and "/>" in line):
                docs.append(doc)          # each story ends with an empty line, also a story without sentences
            elif "<link " in line:
                docs.append(doc)
        sw, en = read("sw"), read("en")
    if len(docs) != len(sw) - 1:
        raise RuntimeError(f"Global Voices: {len(docs)} links but {len(sw) - 1} lines")
    for i, (doc, a, b) in enumerate(zip(docs, sw, en), 1):
        yield f"gv{i}", "gv", clean(a), clean(b), f"Global Voices: sw.globalvoices.org/{doc}", "https://sw.globalvoices.org/" + doc


def massive(raw):
    with tarfile.open(f"{raw}/massive.tar.gz") as t:
        read = lambda L: [json.loads(x) for x in t.extractfile(f"1.1/data/{L}.jsonl").read().decode("utf-8").splitlines()]
        en = {r["id"]: r["utt"] for r in read("en-US")}
        for r in read("sw-KE"):
            js = r.get("judgments") or []
            good = len(js) >= 3 and all(j["grammar_score"] == 4 and j["intent_score"] == 1 and j["spelling_score"] == 2
                                        and j["language_identification"] == "target" for j in js)
            # requests are stored in lower case without punctuation; names swapped in for Kenya are marked 'localization'
            local = any(s["method"] == "localization" for s in r.get("slot_method", []))
            yield f"m{r['id']}", "massive", clean(r["utt"]), clean(en[r["id"]]) if good and not local else "", \
                f"MASSIVE #{r['id']}", "https://github.com/alexa/massive"


def fetch(out, download):
    raw = f"{out}/_raw"
    for name, url in URLS.items():
        download(url, f"{raw}/{name}")
    os.makedirs(f"{out}/swahili", exist_ok=True)
    n = {}
    with open(f"{out}/swahili/sentences.tsv.part", "w", encoding="utf-8") as f:
        f.write("id\tsource\ttext\tenglish\tcredit\tlink\n")
        for fn in (storybooks, global_voices, massive):
            for row in fn(raw):
                f.write("\t".join(row) + "\n")
                n[row[1]] = n.get(row[1], 0) + 1
    os.replace(f"{out}/swahili/sentences.tsv.part", f"{out}/swahili/sentences.tsv")
    return n
