"""Japanese: the most frequent content words in Tatoeba's Japanese sentences (split with SudachiPy), with kana
readings and meanings from JMdict, example sentences from Tatoeba."""
import collections, glob, json, os, zipfile
from sudachipy import Dictionary, SplitMode
import brand
from common import apply_overrides, word_ok, finalize, POOL, DATA, esc, load_tatoeba, load_tatoeba_audio, pick_sentence, sentence_ok, english_profile, best_meaning, EnglishStats

CFG = {"code": "jpn", "name": "Japanese", "title": brand.deck_title("Japanese", "Core 2000"),
       "file": brand.file_name("Japanese", "Core 2000"), "template": "Japanese", "bcp47": "ja", "size": 2000}
KEEP_POS = {"名詞": "noun", "動詞": "verb", "形容詞": "i-adjective", "形状詞": "na-adjective", "副詞": "adverb",
            "代名詞": "pronoun", "連体詞": "pre-noun adjectival", "接続詞": "conjunction", "感動詞": "interjection"}
SKIP_SUB = {"固有名詞", "数詞"}            # names and numbers
SKIP_MISC = {"arch", "obs", "rare", "obsc", "dated", "vulg", "X", "derog"}
KANA = set(chr(c) for c in range(0x3040, 0x3100)) | {"ー"}
_tok = None


def tokenizer():
    global _tok
    if _tok is None:
        _tok = Dictionary(dict="core").create()
    return _tok


def hira(s):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def content_tokens(text):
    """[(lemma, pos label, begin, end)] for content words, plus the number of all words."""
    out, n = [], 0
    for m in tokenizer().tokenize(text, SplitMode.B):
        pos = m.part_of_speech()
        if pos[0] in ("補助記号", "空白", "記号"):
            continue
        n += 1
        if pos[0] in KEEP_POS and pos[1] not in SKIP_SUB:
            out.append((m.dictionary_form(), KEEP_POS[pos[0]], m.begin(), m.end()))
    return out, n


def load_jmdict():
    """headword (kanji or kana spelling) -> [(kana reading, [sense strings])], JMdict order."""
    path = (glob.glob(os.path.join(DATA, "dict", "jmdict-eng-[0-9]*.json.zip")) or [None])[0]
    with zipfile.ZipFile(path) as z:
        data = json.load(z.open(z.namelist()[0]))
    out = collections.defaultdict(list)
    for w in data["words"]:
        kanji = [k["text"] for k in w.get("kanji", [])]
        kanas = w.get("kana", [])
        for spell in kanji + [k["text"] for k in kanas]:
            is_kana = spell not in kanji
            if is_kana and kanji and not any(k.get("common") for k in kanas if k["text"] == spell):
                continue      # kana spelling of a word normally written in kanji: only if listed as common
            reading = spell if is_kana else next(
                (k["text"] for k in kanas if "*" in k.get("appliesToKanji", ["*"]) or spell in k.get("appliesToKanji", [])), "")
            senses = []
            for s in w.get("sense", []):
                if set(s.get("misc", [])) & SKIP_MISC:
                    continue
                ok = s.get("appliesToKanji", ["*"]) if not is_kana else s.get("appliesToKana", ["*"])
                if "*" not in ok and spell not in ok:
                    continue
                g = [x["text"] for x in s.get("gloss", []) if x.get("lang", "eng") == "eng"]
                if g:
                    senses.append("; ".join(g[:3]))
            if senses and reading:
                out[spell].append((reading, senses))
    return out


def build():
    jm = load_jmdict()
    pairs, all_sents = load_tatoeba("jpn")
    audio = load_tatoeba_audio("jpn")
    cnt, pos_of = collections.Counter(), collections.defaultdict(collections.Counter)
    for text, _ in all_sents.values():
        for lem, pos, _, _ in content_tokens(text)[0]:
            if lem in jm:
                cnt[lem] += 1
                pos_of[lem][pos] += 1
    pair_toks, pairs_by_word = [], collections.defaultdict(list)
    for p in pairs:
        toks, n = content_tokens(p["text"])
        pair_toks.append((p, toks, n))
        for lem in {t[0] for t in toks}:
            pairs_by_word[lem].append(p)
    stats = EnglishStats(pairs)
    entries, rank_of = [], {}
    for w, c in cnt.most_common():
        if not word_ok("jpn", w):
            continue
        if c < int(os.environ.get("MINCOUNT", 3)):
            break
        cands = jm[w]
        mean, idx = best_meaning([s for _, s in cands], english_profile(pairs_by_word.get(w, []), stats))
        if not mean:
            continue
        reading = cands[idx][0]
        rank_of[w] = len(entries) + 1
        entries.append({"word": w, "reading": reading if reading != w else "", "pos": pos_of[w].most_common(1)[0][0],
                        "meaning": mean, "rank": len(entries) + 1, "key": w, "count": c,
                        "write": not set(w) <= KANA})      # no Write card for words spelt only in kana
        if len(entries) >= int(CFG["size"] * POOL):
            break
    rank_of[""] = 0   # particles and endings: count as known words when judging a sentence
    by_word = collections.defaultdict(list)
    for p, toks, n in pair_toks:
        lems = [t[0] for t in toks] + [""] * max(0, n - len(toks))   # length = all words, for sentence length
        for lem, _, a, b in toks:
            if lem in rank_of:
                by_word[lem].append((p, lems, (a, b)))
    apply_overrides("jpn", entries)   # hand-written meanings first, so example sentences match them
    used = set()
    for e in entries:
        best = pick_sentence(by_word.get(e["word"], []), used, rank_of, max_len=14,
                             ok=lambda p, h: sentence_ok("jpn", p), meaning=e["meaning"], audio=audio)
        if best:
            p, (a, b) = best
            t = p["text"]
            used.add(p["id"])
            e["sentence"] = esc(t[:a]) + "<b>" + esc(t[a:b]) + "</b>" + esc(t[b:])
            e["cloze"] = esc(t[:a]) + '<span class="blank">' + "＿" * max(2, b - a) + "</span>" + esc(t[b:])
            e["sentence_en"] = p["en"]
            e["credit"] = f"Tatoeba #{p['id']} ({p['user']}) / #{p['en_id']} ({p['en_user']})"
            if p["id"] in audio:
                e["sent_audio"] = audio[p["id"]]
        e.setdefault("credit", "")
        e["tags"] = [f"rank_{(e['rank'] - 1) // 500 + 1}", e["pos"].replace(" ", "_")]
    entries = finalize(entries, CFG["size"])
    sources = [
        ("JMdict (Electronic Dictionary Research and Development Group), via jmdict-simplified",
         "https://www.edrdg.org/edrdg/licence.html", "CC BY-SA 4.0", "Meanings and kana readings"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("SudachiPy and SudachiDict (Works Applications)", "https://github.com/WorksApplications/SudachiPy", "Apache 2.0",
         "Word segmentation and dictionary forms"),
    ]
    people = sorted({(a["user"], a["licence"], "sentence recordings on Tatoeba") for e in entries
                     for a in [e.get("sent_audio")] if a})
    return CFG, entries, sources, people
