"""Extra openly licensed Tamil-English sentences: Tatoeba has fewer than 600 for Tamil.

Writes <CLOZE_FETCH_OUT>/tamil/sentences.tsv (id, source, text, English, credit, link) from:
  - Pratham Books children's stories, via github.com/global-asp/pb-source (only stories marked CC BY in both languages)
  - Wikipedia articles translated from English, via OPUS wikimedia (CC BY-SA 4.0), short complete sentences only
  - the Modern Written Tamil Treebank (CC BY-SA 4.0): a grammar's example sentences, Tamil only
  - MASSIVE 1.1 by Amazon (CC BY 4.0): voice-assistant requests, English kept only where every reviewer approved the Tamil
and tamil/subtitles.txt, a word count of film subtitles (FrequencyWords, CC BY-SA 4.0), for frequencies only.
Called by fetch_data.py when tam is one of the languages."""
import glob, json, os, re, subprocess, tarfile, zipfile
from fetch_swh import clean

PB_REPO, PB_COMMIT = "https://github.com/global-asp/pb-source", "9ea530dfb0011dd1cbaf42e6ffe74aa3ef5733ed"
URLS = {
    "wikimedia-ta.zip": "https://object.pouta.csc.fi/OPUS-wikimedia/v20230407/moses/en-ta.txt.zip",
    "massive.tar.gz": "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz",
    "ta_mwtt.conllu": "https://raw.githubusercontent.com/UniversalDependencies/UD_Tamil-MWTT/master/ta_mwtt-ud-test.conllu",
    "ta_full.txt": "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/ta/ta_full.txt",
}


VERSE = {"0043", "0135", "0152"}        # rhymes, translated freely: the English lines don't match


def split_sentences(page):
    out = []
    for line in page.split("\n"):
        out += [x.strip() for x in re.split(r"(?<=[.!?])[\"']*\s+", line) if re.search(r"\w", x)]
    return out


def align(ta, en):
    """Pairs of sentences on one page, by length: 1-1, 1-2 or 2-1, with a cost for joining. Pages rarely exceed ten sentences."""
    total = sum(map(len, ta)) / max(1, sum(map(len, en)))
    cost = lambda a, b: abs(len(a) - total * len(b)) / (len(a) + total * len(b))
    best = {(0, 0): (0, None)}
    for i in range(len(ta) + 1):
        for j in range(len(en) + 1):
            for di, dj, extra in ((1, 1, 0), (1, 2, 0.15), (2, 1, 0.15), (1, 0, 0.8), (0, 1, 0.8)):
                if (i - di, j - dj) in best:
                    c = best[i - di, j - dj][0] + extra
                    if di and dj:
                        c += cost(" ".join(ta[i - di:i]), " ".join(en[j - dj:j]))
                    if (i, j) not in best or c < best[i, j][0]:
                        best[i, j] = (c, (di, dj))
    out, i, j = [], len(ta), len(en)
    while i or j:
        di, dj = best[i, j][1]
        if di:
            out.append((" ".join(ta[i - di:i]), " ".join(en[j - dj:j])))
        i, j = i - di, j - dj
    return out[::-1]


def story(path):
    parts = re.split(r"\n##[ \t]*(?=\n|$)", open(path, encoding="utf-8").read())
    meta = dict(re.findall(r"^\* ([\w ]+): (.+)$", parts[-1], re.M))
    pages = [split_sentences(clean_page(p)) for p in parts[1:-1]]
    return parts[0].strip("# \n"), pages, meta


def clean_page(p):
    return "\n".join(clean(x) for x in p.split("\n") if not x.startswith(("#", "*", "!")))


def stories(raw):
    d = f"{raw}/pb-source"
    if not os.path.isdir(d):
        subprocess.run(["git", "clone", "-q", PB_REPO, d], check=True)
    subprocess.run(["git", "-C", d, "checkout", "-q", PB_COMMIT], check=True)
    english = {os.path.basename(f)[:4]: f for f in glob.glob(f"{d}/en/[0-9]*.md")}
    for path in sorted(glob.glob(f"{d}/ta/[0-9]*.md")):
        n = os.path.basename(path)[:4]
        title, pages, meta = story(path)
        if meta.get("License") != "[CC-BY]":
            continue
        title_en, pages_en = title, []
        if n in english and n not in VERSE:
            title_en, pages_en, m = story(english[n])
            if m.get("License") != "[CC-BY]":
                pages_en = []
        if len(pages) == len(pages_en):
            pairs = [p for a, b in zip(pages, pages_en) for p in align(a, b)]
        elif pages_en:                               # pages were split differently: line up the whole story
            pairs = align([x for p in pages for x in p], [x for p in pages_en for x in p])
        else:
            pairs = [(x, "") for p in pages for x in p]
        credit = f"Pratham Books: {title_en} ({meta.get('Text', '')}; Tamil: {meta.get('Translation', meta.get('Text', ''))})"
        for i, (a, b) in enumerate(pairs, 1):
            yield f"pb{n}-{i}", "pb", a, b, credit, "https://github.com/global-asp/pb-source"


def wikipedia(raw):
    seen = set()
    with zipfile.ZipFile(f"{raw}/wikimedia-ta.zip") as z:
        ta, en = (z.read(f"wikimedia.en-ta.{x}").decode("utf-8").split("\n") for x in ("ta", "en"))
    for i, (a, b) in enumerate(zip(ta, en), 1):
        a, b = clean(a), clean(b)
        n, m = len(a.split()), len(b.split())
        if not 3 <= n <= 10 or a in seen or not re.search(r"[\u0b80-\u0bff][.?!]$", a) or not re.match(r"[A-Z].*[a-z][.?!]$", b):
            continue
        if re.search(r"[A-Za-z@#\[\]()|/:*_\"'\u200b]|\d{3}|[.?!] ", a) or re.search(r"[@#\[\]()|*_:\"]|[.?!] [A-Z]", b) or not 0.8 <= m / n <= 2.6:
            continue
        seen.add(a)
        yield f"w{i}", "wiki", a, b, f"Wikipedia, OPUS wikimedia #{i}", "https://ta.wikipedia.org"


def treebank(raw):
    with open(f"{raw}/ta_mwtt.conllu", encoding="utf-8") as f:
        for i, text in re.findall(r"^# sent_id = (\S+)\n(?:# (?!text =).*\n)*# text = (.+)$", f.read(), re.M):
            yield f"t{i}", "mwtt", re.sub(r"\s+([.,?!])", r"\1", clean(text)), "", f"Modern Written Tamil Treebank #{i}", \
                "https://github.com/UniversalDependencies/UD_Tamil-MWTT"


def massive(raw):
    with tarfile.open(f"{raw}/massive.tar.gz") as t:
        read = lambda L: [json.loads(x) for x in t.extractfile(f"1.1/data/{L}.jsonl").read().decode("utf-8").splitlines()]
        en = {r["id"]: r["utt"] for r in read("en-US")}
        for r in read("ta-IN"):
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
    os.makedirs(f"{out}/tamil", exist_ok=True)
    n = {}
    with open(f"{out}/tamil/sentences.tsv.part", "w", encoding="utf-8") as f:
        f.write("id\tsource\ttext\tenglish\tcredit\tlink\n")
        for fn in (stories, wikipedia, treebank, massive):
            for row in fn(raw):
                f.write("\t".join(row) + "\n")
                n[row[1]] = n.get(row[1], 0) + 1
    with open(f"{raw}/ta_full.txt", encoding="utf-8") as a, open(f"{out}/tamil/subtitles.txt", "w", encoding="utf-8") as b:
        b.write(a.read())
    os.replace(f"{out}/tamil/sentences.tsv.part", f"{out}/tamil/sentences.tsv")
    return n
