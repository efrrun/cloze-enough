"""Extra openly licensed Levantine Arabic data: Tatoeba has only a few hundred sentences.

Writes <CLOZE_FETCH_OUT>/levantine/sentences.tsv (id, source, text, English, credit) from:
  - Maknuune, the open Palestinian Arabic lexicon (CC BY-SA 4.0): example sentences written by its Palestinian
    authors, without translations. Read from the TeX files of its printed edition.
  - Tatoeba (CC BY 2.0 FR), both of its Levantine codes (apc, ajp)
and <CLOZE_FETCH_OUT>/levantine/maknuune.jsonl, the lexicon's words, forms, pronunciations and glosses.
Called by fetch_data.py when apc is one of the languages."""
import bz2, hashlib, json, os, re, unicodedata, urllib.parse

MAKNUUNE = "https://raw.githubusercontent.com/CAMeL-Lab/maknuune_lexicon/main/maknuune_dict/letter_sections/"
LETTERS = "ءبتثجحخدذرزسشصضطظعغفقكلمنهوي"
TATOEBA = "https://downloads.tatoeba.org/exports/per_language/"
QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "\u00a0": " ", "¿": "؟"})
AR = r"\\foreignlanguage\{arabic\}\{"
BULLET = r"$\bullet$"


def clean(s):
    s = unicodedata.normalize("NFC", s).translate(QUOTES)
    s = re.sub("[\u0640\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def plain(tex):
    tex = re.sub(r"\\color\{\w+\}|\\[a-zA-Z]+|[{}]", "", tex.replace("{arabic}", ""))
    return clean(tex.replace("\\ ", " ").replace("~", " ").replace("\\", ""))


def glosses(tex):
    tex = re.sub(r"\(msa\..*?\)\\color\{black\}", "", tex)
    found = re.findall(r"\\textbf\{\d+\.\}~(.*?)(?=\\textbf\{\d+\.\}~|\\ |$)", tex)
    return list(dict.fromkeys(plain(g).strip(" .") for g in found))


def entry(line):
    """One line of the printed lexicon: a word with its forms, set phrases and examples."""
    e = {"pos": "", "forms": [], "glosses": [], "phrases": [], "examples": []}
    m = re.search(r"\\begin\{flushright\}(.*?)\\end\{flushright\}", line)
    if m:
        # several examples are printed right to left, so the last one is written first
        texts = re.sub(r"^.*?أمثلة\}+:", "", m.group(1)).split(BULLET)
        e["examples"] = [t for t in map(plain, reversed(texts)) if t]
        line = line[:m.start()]
    for part in re.sub(r"\\footnote\{[^{}]*\}", "", line).split(BULLET):
        said = re.search(r"/(?:\\sffamily )?\{+\\sffamily (.*?)\}+/", part)
        said = plain(said.group(1)) if said else ""
        if r"\textsc{ph.}" in part:
            m = re.search(AR + r"(.*?)\}\\color", part)
            if m:
                e["phrases"].append([plain(m.group(1)), said, glosses(part)])
            continue
        m = re.search(r"\\textbf\{" + AR + r"([^}]*)\}", part)
        if not m:
            continue
        feature = re.search(r"\\ \[([^\]]*)\]\\ ", part)
        e["forms"].append([clean(m.group(1)), said, feature.group(1) if feature else ""])
        pos = re.search(r"\\textsc\{([^}]*)\}", part)
        e["pos"] = e["pos"] or (pos.group(1).replace(r"\textunderscore ", "_") if pos else "")
        e["glosses"] += [g for g in glosses(part) if g not in e["glosses"]]
    return e if e["forms"] else None


def fetch(out, download):
    raw = f"{out}/_raw/levantine"
    os.makedirs(f"{out}/levantine", exist_ok=True)
    rows, seen = [], set()
    with open(f"{out}/levantine/maknuune.jsonl", "w", encoding="utf-8") as o:
        for i, letter in enumerate(LETTERS):
            download(MAKNUUNE + urllib.parse.quote(letter) + ".tex", f"{raw}/{i:02d}.tex")
            with open(f"{raw}/{i:02d}.tex", encoding="utf-8") as f:
                for line in f:
                    e = entry(line) if line.startswith(r"{\setlength\topsep") else None
                    if not e:
                        continue
                    o.write(json.dumps(e, ensure_ascii=False) + "\n")
                    for t in e["examples"]:
                        # the lexicon does not number its examples: the id is made from the text
                        sid = "mk" + hashlib.sha1(t.encode("utf-8")).hexdigest()[:8]
                        if sid not in seen:
                            seen.add(sid)
                            rows.append((sid, "maknuune", t, "", f"Maknuune, entry {e['forms'][0][0]}"))
    english = {}
    for code in ("apc", "ajp"):
        for name in (f"{code}_sentences_detailed.tsv.bz2", f"{code}-eng_links.tsv.bz2"):
            download(f"{TATOEBA}{code}/{name}", f"{raw}/{name}")
        with bz2.open(f"{raw}/{code}-eng_links.tsv.bz2", "rt", encoding="utf-8") as f:
            for line in f:
                a, b = line.split()[:2]
                english.setdefault(a, b)
    eng = download(TATOEBA + "eng/eng_sentences_detailed.tsv.bz2", f"{out}/_raw/eng_detailed.tsv.bz2")
    wanted, text = set(english.values()), {}
    with bz2.open(eng, "rt", encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if p[0] in wanted:
                text[p[0]] = (clean(p[2]), p[3])
    for code in ("apc", "ajp"):
        with bz2.open(f"{raw}/{code}_sentences_detailed.tsv.bz2", "rt", encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if not re.search("[\u0621-\u064a]", p[2]) or p[0] in seen:      # some are in Latin letters
                    continue
                seen.add(p[0])
                en, user = text.get(english.get(p[0]), ("", ""))
                name = lambda u: "" if u in ("", r"\N") else f" ({u})"
                credit = f"Tatoeba #{p[0]}{name(p[3])}" + (f" / #{english[p[0]]}{name(user)}" if en else "")
                rows.append((p[0], "tatoeba", clean(p[2]), en, credit))
    with open(f"{out}/levantine/sentences.tsv", "w", encoding="utf-8") as f:
        f.write("id\tsource\ttext\tenglish\tcredit\n")
        f.writelines("\t".join(r) + "\n" for r in rows)
    return len(rows)
