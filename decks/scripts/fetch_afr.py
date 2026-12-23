"""Extra openly licensed Afrikaans-English sentences: Tatoeba has fewer than 4,000 for Afrikaans.

Writes <CLOZE_FETCH_OUT>/afrikaans/sentences.tsv (id, source, text, English, credit, link) from:
  - African Storybook stories, via github.com/global-asp/asp-source (only stories marked CC BY in both languages)
  - SMOL by Google (CC BY 4.0): sentences translated by people
  - Wikipedia articles translated between English and Afrikaans, via OPUS wikimedia (CC BY-SA 4.0), short sentences only
  - NTREX-128 by Microsoft (CC BY-SA 4.0): translated news sentences
  - MASSIVE 1.1 by Amazon (CC BY 4.0): voice-assistant requests, English kept only where every reviewer approved the Afrikaans
  - Mozilla Common Voice sentence collection (CC0), Afrikaans only
and afrikaans/subtitles.txt, a word count of film subtitles (FrequencyWords, CC BY-SA 4.0), for frequencies only.
Called by fetch_data.py when afr is one of the languages."""
import glob, json, os, re, subprocess, tarfile, zipfile
from fetch_swh import ASP_COMMIT, ASP_REPO, clean
from fetch_tam import align

RAW = "https://raw.githubusercontent.com"
URLS = {
    "wikimedia-af.zip": "https://object.pouta.csc.fi/OPUS-wikimedia/v20230407/moses/af-en.txt.zip",
    "massive.tar.gz": "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz",
    "smol-af.jsonl": "https://huggingface.co/datasets/google/smol/resolve/main/smolsent/en_af.jsonl",
    "ntrex-af.txt": f"{RAW}/MicrosoftTranslator/NTREX/main/NTREX-128/newstest2019-ref.afr.txt",
    "ntrex-en.txt": f"{RAW}/MicrosoftTranslator/NTREX/main/NTREX-128/newstest2019-src.eng.txt",
    "cv-af.txt": f"{RAW}/common-voice/common-voice/main/server/data/af/sentence-collector.txt",
    "subtitles-af.txt": f"{RAW}/hermitdave/FrequencyWords/master/content/2018/af/af_full.txt",
}


def sentences(page):
    """A story page as sentences. Lines are broken for layout, so join them first."""
    page = clean(" ".join(x for x in page.split("\n") if not x.startswith(("#", "*", "!"))))
    return [x.strip() for x in re.split(r"(?<=[.!?])[\"']?\s+(?=[\"'A-ZÊËÔ])", page) if re.search(r"\w", x)]


def storybooks(raw):
    d = f"{raw}/asp"
    if not os.path.isdir(f"{d}/af"):
        subprocess.run(["git", "init", "-q", d], check=True)
        subprocess.run(["git", "-C", d, "fetch", "-q", "--depth", "1", ASP_REPO, ASP_COMMIT], check=True)
        subprocess.run(["git", "-C", d, "checkout", "-q", ASP_COMMIT], check=True)
    stories = {"af": {}, "en": {}}
    for lang in stories:
        for path in glob.glob(f"{d}/{lang}/[0-9][0-9][0-9][0-9]_*.md"):
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if re.search(r"^\* *License: *\[CC-BY\] *$", text, re.M):
                stories[lang][os.path.basename(path)[:4]] = text
    for num in sorted(set(stories["af"]) & set(stories["en"])):
        af, en = stories["af"][num], stories["en"][num]
        title = clean(af.split("\n", 1)[0].lstrip("# "))
        info = dict(re.findall(r"^\* *(Text|Translation): *(.+?) *$", af, re.M))
        who = info.get("Text", "") + (f", tr. {info['Translation']}" if info.get("Translation") else "")
        pages = [[sentences(p) for p in re.split(r"^##\s*$", x, flags=re.M)[1:-1]] for x in (af, en)]
        if len(pages[0]) != len(pages[1]):
            pages = [[[s for p in x for s in p]] for x in pages]        # split differently: line up the whole story
        k = 0
        for a, b in zip(*pages):
            for x, y in align(a, b) if a and b else [(s, "") for s in a]:
                k += 1
                yield f"asp{num}.{k}", "asp", x, y, f"African Storybook: {title} ({who})", "https://www.africanstorybook.org"


def smol(raw):
    with open(f"{raw}/smol-af.jsonl", encoding="utf-8") as f:
        for r in map(json.loads, f):
            yield f"s{r['id']}", "smol", clean(r["trg"]), clean(r["src"]), f"SMOL #{r['id']}", \
                "https://huggingface.co/datasets/google/smol"


def wikipedia(raw):
    seen = set()
    with zipfile.ZipFile(f"{raw}/wikimedia-af.zip") as z:
        af, en = (z.read(f"wikimedia.af-en.{x}").decode("utf-8").split("\n") for x in ("af", "en"))
    for i, (a, b) in enumerate(zip(af, en), 1):
        a, b = clean(a), clean(b)
        n, m = len(a.split()), len(b.split())
        if not 3 <= n <= 14 or a in seen or not re.match(r"(?:'n )?[A-ZÊËÔ].*[a-zêëôûé][.?!]$", a) or not re.match(r"[A-Z].*[a-z][.?!]$", b):
            continue
        if re.search(r"[@#\[\]()|/*_:;\"]|[.?!] |\d{3}", a + b[:-1]) or not 0.6 <= m / n <= 1.7:
            continue
        seen.add(a)
        yield f"w{i}", "wiki", a, b, f"Wikipedia, OPUS wikimedia #{i}", "https://af.wikipedia.org"


def ntrex(raw):
    with open(f"{raw}/ntrex-af.txt", encoding="utf-8") as f, open(f"{raw}/ntrex-en.txt", encoding="utf-8") as g:
        for i, (a, b) in enumerate(zip(f, g), 1):
            yield f"nt{i}", "ntrex", clean(a), clean(b), f"NTREX-128 #{i}", "https://github.com/MicrosoftTranslator/NTREX"


def massive(raw):
    with tarfile.open(f"{raw}/massive.tar.gz") as t:
        read = lambda L: [json.loads(x) for x in t.extractfile(f"1.1/data/{L}.jsonl").read().decode("utf-8").splitlines()]
        en = {r["id"]: r["utt"] for r in read("en-US")}
        for r in read("af-ZA"):
            js = r.get("judgments") or []
            good = len(js) >= 3 and all(j["grammar_score"] == 4 and j["intent_score"] == 1 and j["spelling_score"] == 2
                                        and j["language_identification"] == "target" for j in js)
            local = any(s["method"] == "localization" for s in r.get("slot_method", []))   # names swapped for local ones
            yield f"m{r['id']}", "massive", clean(r["utt"]), clean(en[r["id"]]) if good and not local else "", \
                f"MASSIVE #{r['id']}", "https://github.com/alexa/massive"


def common_voice(raw):
    with open(f"{raw}/cv-af.txt", encoding="utf-8") as f:
        for i, a in enumerate(f, 1):
            if a.strip():
                yield f"cv{i}", "cv", clean(a), "", f"Common Voice #{i}", "https://github.com/common-voice/common-voice"


def fetch(out, download):
    raw = f"{out}/_raw"
    for name, url in URLS.items():
        download(url, f"{raw}/{name}")
    os.makedirs(f"{out}/afrikaans", exist_ok=True)
    n = {}
    with open(f"{out}/afrikaans/sentences.tsv.part", "w", encoding="utf-8") as f:
        f.write("id\tsource\ttext\tenglish\tcredit\tlink\n")
        for fn in (storybooks, smol, wikipedia, ntrex, massive, common_voice):
            for row in fn(raw):
                f.write("\t".join(row) + "\n")
                n[row[1]] = n.get(row[1], 0) + 1
    with open(f"{raw}/subtitles-af.txt", encoding="utf-8") as a, open(f"{out}/afrikaans/subtitles.txt", "w", encoding="utf-8") as b:
        b.write(a.read())
    os.replace(f"{out}/afrikaans/sentences.tsv.part", f"{out}/afrikaans/sentences.tsv")
    return n
