"""Mandarin (Taiwan): the most frequent words in Tatoeba's Mandarin sentences, shown in Traditional characters
with Taiwan glyph forms and Taiwan readings where CC-CEDICT gives one, meanings from CC-CEDICT."""
import collections, os, re
import jieba
from opencc import OpenCC
import brand
from common import DATA, esc, load_tatoeba, load_tatoeba_audio, pick_sentence, english_profile, best_meaning, EnglishStats
from lang_yue import read_zip_lines, LINE, clean_glosses, HAN

CFG = {"code": "cmn", "name": "Mandarin", "title": brand.deck_title("Mandarin", "Taiwan 2000"),
       "file": brand.file_name("Mandarin", "Taiwan 2000"), "template": "Han characters", "bcp47": "zh-TW", "size": 2000}
TO_SIMP, TO_TW = OpenCC("t2s"), OpenCC("s2tw")
TW_PR = re.compile(r"Taiwan pr\. \[([^\]]+)\]")
TONES = {"a": "āáǎà", "e": "ēéěè", "i": "īíǐì", "o": "ōóǒò", "u": "ūúǔù", "ü": "ǖǘǚǜ"}
jieba.setLogLevel(60)


def syllable_mark(s):
    """'hao3' -> 'hǎo', 'lu:4' -> 'lǜ'."""
    s = s.replace("u:", "ü").replace("v", "ü")
    m = re.match(r"^([a-zü]+)([1-5])$", s, re.I)
    if not m:
        return s
    body, tone = m.group(1), int(m.group(2))
    if tone == 5:
        return body
    low = body.lower()
    if "a" in low:
        i = low.index("a")
    elif "e" in low:
        i = low.index("e")
    elif "ou" in low:
        i = low.index("o")
    else:
        i = max(low.rfind(v) for v in "iouü")
    if i < 0:
        return body
    return body[:i] + TONES[low[i]][tone - 1] + body[i + 1:]


def pinyin(numbered):
    return " ".join(syllable_mark(s) for s in numbered.split())


def load_cedict():
    """trad headword -> [(pinyin, glosses)] without proper nouns; also the set of all trad headwords."""
    out = collections.defaultdict(list)
    for line in read_zip_lines(os.path.join(DATA, "dict", "cedict_1_0_ts_utf-8_mdbg.zip")):
        m = LINE.match(line)
        if not m or not m.group(5) or m.group(3)[:1].isupper():
            continue
        out[m.group(1)].append((m.group(3), m.group(5).split("/")))
    return out


def to_taiwan(text):
    """(display text in Traditional characters, simplified copy of the same length for the segmenter)."""
    simp = TO_SIMP.convert(text)
    shown = text if simp != text else TO_TW.convert(text)   # already Traditional: keep the writer's own text
    return shown, simp


def segment(text):
    shown, simp = to_taiwan(text)
    if len(shown) != len(simp):
        return shown, []
    toks, i = [], 0
    for t in jieba.cut(simp):
        w = shown[i:i + len(t)]
        i += len(t)
        if HAN.match(w):
            toks.append(w)
    return shown, toks


def build():
    cedict = load_cedict()
    pairs, all_sents = load_tatoeba("cmn")
    audio = load_tatoeba_audio("cmn")
    cnt = collections.Counter()
    for text, _ in all_sents.values():
        cnt.update(t for t in segment(text)[1] if t in cedict)
    pair_toks, pairs_by_word = [], collections.defaultdict(list)
    for p in pairs:
        shown, toks = segment(p["text"])
        p = dict(p, text=shown)
        pair_toks.append((p, toks))
        for t in set(toks):
            pairs_by_word[t].append(p)
    stats = EnglishStats(pairs)
    entries, rank_of = [], {}
    for w, c in cnt.most_common():
        if c < int(os.environ.get("MINCOUNT", 3)):
            break
        cands = [(pin, clean_glosses(gl), gl) for pin, gl in cedict[w]]
        cands = [x for x in cands if x[1]]
        if not cands:
            continue
        mean, idx = best_meaning([g for _, g, _ in cands], english_profile(pairs_by_word.get(w, []), stats))
        if not mean:
            continue
        pin, _, raw = cands[idx]
        tw = next((m.group(1) for g in raw for m in [TW_PR.search(g)] if m), None)
        rank_of[w] = len(entries) + 1
        entries.append({"word": w, "reading": pinyin(tw or pin), "pos": "", "meaning": mean,
                        "rank": len(entries) + 1, "key": w, "count": c, "tw_reading": bool(tw)})
        if len(entries) >= CFG["size"]:
            break
    by_word = collections.defaultdict(list)
    for p, toks in pair_toks:
        for t in set(toks):
            if t in rank_of:
                by_word[t].append((p, toks, t))
    used = set()
    for e in entries:
        best = pick_sentence(by_word.get(e["word"], []), used, rank_of, max_len=12)
        if best:
            p, _ = best
            t = p["text"]
            i = t.find(e["word"])
            if i >= 0:
                used.add(p["id"])
                e["sentence"] = esc(t[:i]) + "<b>" + esc(e["word"]) + "</b>" + esc(t[i + len(e["word"]):])
                e["cloze"] = esc(t[:i]) + '<span class="blank">' + "＿" * len(e["word"]) + "</span>" + esc(t[i + len(e["word"]):])
                e["sentence_en"] = p["en"]
                e["credit"] = f"Tatoeba #{p['id']} ({p['user']}) / #{p['en_id']} ({p['en_user']})"
                if p["id"] in audio:
                    e["sent_audio"] = audio[p["id"]]
        e.setdefault("credit", "")
        e["tags"] = [f"rank_{(e['rank'] - 1) // 500 + 1}"] + (["taiwan_reading"] if e.pop("tw_reading") else [])
    sources = [
        ("CC-CEDICT", "https://cc-cedict.org", "CC BY-SA 4.0", "Meanings and pinyin readings (Taiwan readings where listed)"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR",
         "Word frequencies, example sentences and translations (Simplified sentences converted to Traditional characters)"),
        ("OpenCC", "https://github.com/BYVoid/OpenCC", "Apache 2.0", "Simplified to Traditional (Taiwan) conversion"),
        ("jieba", "https://github.com/fxsjy/jieba", "MIT", "Word segmentation"),
    ]
    people = sorted({(a["user"], a["licence"], "sentence recordings on Tatoeba") for e in entries
                     for a in [e.get("sent_audio")] if a})
    return CFG, entries, sources, people
