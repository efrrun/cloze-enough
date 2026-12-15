"""Cantonese: 'Spoken Cantonese 2000' - the most frequent words of everyday Hong Kong Cantonese,
in Traditional characters with Jyutping, for heritage speakers learning to read what they say."""
import collections, io, json, os, re, zipfile
import pycantonese
from common import apply_overrides, word_ok, finalize, POOL, DATA, esc, load_tatoeba, load_tatoeba_audio, pick_sentence, sentence_ok, inside_longer_han_word, english_profile, best_meaning, EnglishStats

import brand
CFG = {"code": "yue", "name": "Cantonese", "title": brand.deck_title("Cantonese", "Spoken 2000"),
       "file": brand.file_name("Cantonese", "Spoken 2000"), "template": "Han characters", "bcp47": "zh-HK", "size": 2000}
FREQ = os.environ.get("CLOZE_YUE_FREQ", "data/yue_freq.json")
VARIANTS = {"𡃉": "㗎", "囖": "囉", "噃": "噃"}
HAN = re.compile(r"^[㐀-鿿\U00020000-\U0002ffff]+$")
LINE = re.compile(r"^(\S+) (\S+) \[([^\]]*)\](?: \{([^}]*)\})?(?: /(.*)/)?")
SKIP_GLOSS = re.compile(r"^(surname |variant of|old variant|archaic variant|used in |see |CL:|abbr\. for|Japanese variant|\(old\)|\(Taiwan pr\.)", re.I)


def read_zip_lines(path):
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.endswith((".u8", ".txt")) and not n.startswith("__"):
                for line in io.TextIOWrapper(z.open(n), encoding="utf-8"):
                    if not line.startswith("#"):
                        yield line.rstrip("\n")


def load_dicts():
    d = os.path.join(DATA, "dict")
    canto = collections.defaultdict(list)   # trad -> [(jyutping, [glosses], source)]
    readings = collections.defaultdict(list)
    for line in read_zip_lines(f"{d}/cccanto-170202.zip"):
        m = LINE.match(line)
        if m and m.group(5):
            canto[m.group(1)].append((m.group(4) or "", m.group(5).split("/"), "CC-Canto"))
    for line in read_zip_lines(f"{d}/cccedict-canto-readings-150923.zip"):
        m = LINE.match(line)
        if m and m.group(4):
            readings[m.group(1)].append(m.group(4))
    cedict = collections.defaultdict(list)
    for line in read_zip_lines(f"{d}/cedict_1_0_ts_utf-8_mdbg.zip"):
        m = LINE.match(line)
        if m and m.group(5):
            proper = m.group(3)[:1].isupper()
            cedict[m.group(1)].append((m.group(3), m.group(5).split("/"), proper))
    return canto, readings, cedict


POS_LABEL = re.compile(r"\((?:verb|adverb|noun|adjective|adj|particle|interjection|phrase|pronoun|classifier|"
                       r"conjunction|preposition|measure word|sentence final particle)[^)]*\)", re.I)
PINYIN_AFTER_HAN = re.compile(r"([\u3400-\u9fff]+)[a-zāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü]+[1-5]?", re.I)


def clean_glosses(gl):
    out = []
    for g in gl:
        g = POS_LABEL.sub(";", g)
        g = PINYIN_AFTER_HAN.sub(r"\1", g)
        for part in re.split(r";|\s\d+\.\s*|^\d+\.\s*", g):
            part = re.sub(r"^\d+\.\s*", "", part.strip(" ,.;")).strip()
            if not part or SKIP_GLOSS.match(part):
                continue
            part = re.sub(r"\s*\((Cantonese|Cant\.)\)\s*", " ", part).strip()
            part = re.sub(r"\s*\[[^\]]*\]", "", part)          # embedded pinyin in brackets
            part = re.sub(r"\s*\b(M|CL):\s*\S+", "", part).strip()   # measure-word notes
            part = re.sub(r"\|\S+", "", part)                     # trad|simp pairs
            if part and part not in out:
                out.append(part)
    return out


def meaning_for(word, jp, canto, cedict, prof):
    """Candidate entries from CC-Canto (Cantonese senses first) and CC-CEDICT; pick the one whose senses
    match how the word is translated in real sentences. Returns (meaning, source) or (None, None)."""
    groups, srcs = [], []
    for jy, gl, src in sorted(canto.get(word, []), key=lambda x: x[0] != jp):
        g = clean_glosses(gl)
        if g:
            groups.append(g); srcs.append("CC-Canto")
    for pin, gl, proper in cedict.get(word, []):
        g = clean_glosses(gl)
        if g and not proper:
            groups.append(g); srcs.append("CC-CEDICT")
    if not groups:
        return None, None
    m, idx = best_meaning(groups, prof)
    return (m, srcs[idx]) if m else (None, None)


def build():
    canto, readings, cedict = load_dicts()
    freq = json.load(open(FREQ, encoding="utf-8"))["score"]
    pairs, _ = load_tatoeba("yue")
    audio = load_tatoeba_audio("yue")
    pair_toks, pairs_by_word = [], collections.defaultdict(list)
    for p in pairs:
        toks = [t for t in pycantonese.segment(p["text"].replace(" ", "")) if HAN.match(t)]
        toks = ["".join(VARIANTS.get(ch, ch) for ch in t) for t in toks]
        pair_toks.append((p, toks))
        for t in set(toks):
            pairs_by_word[t].append(p)
    stats = EnglishStats(pairs)
    entries, rank_of, seen = [], {}, set()
    for w, sc in freq:
        if not word_ok("yue", w):
            continue
        w = "".join(VARIANTS.get(ch, ch) for ch in w)
        if w in seen or not HAN.match(w) or len(w) > 4:
            continue
        seen.add(w)
        jp = " ".join(j or "?" for _, j in pycantonese.characters_to_jyutping(w)) if w else ""
        if "?" in jp or not jp:
            r = readings.get(w)
            jp = r[0] if r else ""
        mean, src = meaning_for(w, jp, canto, cedict, english_profile(pairs_by_word.get(w, []), stats))
        if not mean or not jp:
            continue
        rank_of[w] = len(entries) + 1
        entries.append({"word": w, "reading": jp, "pos": "", "meaning": mean, "src": src,
                        "rank": len(entries) + 1, "key": w, "tags": []})
        if len(entries) >= int(CFG["size"] * POOL * 2):   # few translated sentences: look further down the list
            break
    # example sentences from Tatoeba (Cantonese with English translation)
    by_word = collections.defaultdict(list)
    for p, toks in pair_toks:
        for t in set(toks):
            if t in rank_of:
                by_word[t].append((p, toks, t))
    vocab = set(canto) | set(cedict)

    def ok(p, w):
        i = p["text"].find(w)
        # 渠 is a non-standard spelling of 佢 ('he, she') in Tatoeba: keep it out of the examples
        return (i >= 0 and sentence_ok("yue", p) and not inside_longer_han_word(p["text"], i, i + len(w), vocab)
                and ("渠" in w or "渠" not in p["text"]))

    apply_overrides("yue", entries)   # hand-written meanings first, so example sentences match them
    used = set()
    for e in entries:
        best = pick_sentence(by_word.get(e["word"], []), used, rank_of, max_len=12, ok=ok, meaning=e["meaning"], audio=audio)
        if best:
            p, hit = best
            used.add(p["id"])
            i = p["text"].find(e["word"])
            if i < 0:
                continue
            t = p["text"]
            e["sentence"] = esc(t[:i]) + "<b>" + esc(e["word"]) + "</b>" + esc(t[i + len(e["word"]):])
            e["cloze"] = esc(t[:i]) + '<span class="blank">' + "＿" * len(e["word"]) + "</span>" + esc(t[i + len(e["word"]):])
            e["sentence_en"] = p["en"]
            e["credit"] = f"Tatoeba #{p['id']} ({p['user']}) / #{p['en_id']} ({p['en_user']})"
            if p["id"] in audio:
                e["sent_audio"] = audio[p["id"]]
        e.setdefault("credit", "")
        e["tags"] = [f"rank_{(e['rank'] - 1) // 500 + 1}", "src_" + e["src"].replace("-", "").lower()]
    entries = finalize(entries, CFG["size"])
    sources = [
        ("CC-Canto", "https://cantonese.org", "CC BY-SA 3.0", "Cantonese meanings"),
        ("CC-CEDICT", "https://cc-cedict.org", "CC BY-SA 4.0", "Additional meanings"),
        ("CC-CEDICT Cantonese readings (cantonese.org)", "https://cantonese.org", "CC BY-SA 3.0", "Jyutping readings"),
        ("rime-cantonese (via PyCantonese)", "https://github.com/rime/rime-cantonese", "CC BY 4.0", "Jyutping readings"),
        ("Hong Kong Cantonese Corpus (HKCanCor), via PyCantonese", "https://github.com/fcbond/hkcancor", "CC BY 4.0", "Word frequencies"),
        ("Cantonese-Traditional Chinese Parallel Corpus (CTCPC)", "https://huggingface.co/datasets/raptorkwok/cantonese-traditional-chinese-parallel-corpus", "CC0 1.0", "Word frequencies"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Example sentences and translations"),
    ]
    people = sorted({(a["user"], a["licence"], "sentence recordings on Tatoeba") for e in entries
                     for a in [e.get("sent_audio")] if a})
    return CFG, entries, sources, people
