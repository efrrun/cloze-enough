"""Korean: the most frequent content words in Tatoeba's Korean sentences (split with Kiwi), meanings and IPA from
English Wiktionary (via kaikki.org), example sentences from Tatoeba, audio from Wikimedia Commons and Tatoeba."""
import collections, os
from kiwipiepy import Kiwi
import brand
from common import apply_overrides, word_ok, finalize, POOL, esc, load_tatoeba, load_tatoeba_audio, load_commons_audio, pick_sentence, sentence_ok, english_profile, best_meaning, EnglishStats
from lang_wikt import load_wikt, norm, POS_NAMES

CFG = {"code": "kor", "name": "Korean", "title": brand.deck_title("Korean", "Core 2000"),
       "file": brand.file_name("Korean", "Core 2000"), "template": "Hangul", "bcp47": "ko", "size": 2000}
# Kiwi tag -> part of speech; verbs and adjectives get their dictionary form (stem + 다)
TAGS = {"NNG": "noun", "NP": "pronoun", "NR": "number", "VV": "verb", "VA": "adjective", "MAG": "adverb",
        "MAJ": "conjunction", "MM": "determiner", "IC": "interjection", "XR": "noun"}
_kiwi = None


def kiwi():
    global _kiwi
    if _kiwi is None:
        _kiwi = Kiwi()
    return _kiwi


def content_tokens(text):
    """[(lemma, pos, begin, end)] and the number of words. Verbs and adjectives span their whole written word
    (the conjugated form), nouns only the noun, so particles stay visible."""
    out, n = [], 0
    toks = kiwi().tokenize(text)
    for k, t in enumerate(toks):
        tag = t.tag.split("-")[0]
        if tag.startswith(("S", "W")):
            continue
        n += 1
        if tag not in TAGS:
            continue
        nxt = toks[k + 1].tag.split("-")[0] if k + 1 < len(toks) else ""
        if tag in ("NNG", "XR") and nxt == "XSN" and toks[k + 1].start == t.start + t.len:
            continue      # 보수 + 적 = 보수적 'conservative': a different word from 보수 'pay'
        a, b = t.start, t.start + t.len
        if tag in ("NNG", "XR") and nxt in ("XSV", "XSA") and toks[k + 1].start == t.start + t.len:
            # 공부 + 하다 = 공부하다 'to study': teach the verb, blank the whole written word
            lem = t.form + toks[k + 1].form + "다"
            while b < len(text) and not text[b].isspace() and text[b] not in ".,!?\"'":
                b += 1
            out.append((lem, "verb" if nxt == "XSV" else "adjective", a, b))
            continue
        if tag in ("VV", "VA"):
            lem = t.lemma if t.lemma.endswith("다") else t.form + "다"
            while b < len(text) and not text[b].isspace() and text[b] not in ".,!?\"'":
                b += 1
        else:
            lem = t.form
        out.append((lem, TAGS[tag], a, b))
    return out, n


def build():
    lemmas, _ = load_wikt("kor")
    pairs, all_sents = load_tatoeba("kor")
    s_audio = load_tatoeba_audio("kor")
    w_audio = load_commons_audio("kor")
    cnt, pos_of = collections.Counter(), collections.defaultdict(collections.Counter)
    for text, _ in all_sents.values():
        for lem, pos, _, _ in content_tokens(text)[0]:
            lem = norm(lem)
            if lem in lemmas:
                cnt[lem] += 1
                pos_of[lem][pos] += 1
    pair_toks, pairs_by_word = [], collections.defaultdict(list)
    for p in pairs:
        toks, n = content_tokens(p["text"])
        toks = [(norm(l), pos, a, b) for l, pos, a, b in toks]
        pair_toks.append((p, toks, n))
        for lem in {t[0] for t in toks}:
            pairs_by_word[lem].append(p)
    stats = EnglishStats(pairs)
    entries, rank_of = [], {}
    # Korean has far fewer Tatoeba sentences than the big languages, so any word Wiktionary confirms counts
    for w, c in cnt.most_common():
        if not word_ok("kor", w):
            continue
        if c < int(os.environ.get("MINCOUNT", 1)):
            break
        ents = lemmas[w]
        mean, idx = best_meaning([e["_glosses"] for e in ents], english_profile(pairs_by_word.get(w, []), stats))
        if not mean:
            continue
        main = ents[idx]
        ipa = next((s["ipa"] for s in main.get("sounds", []) if s.get("ipa")), "")
        rank_of[w] = len(entries) + 1
        entries.append({"word": w, "reading": ipa, "pos": POS_NAMES.get(main.get("pos"), pos_of[w].most_common(1)[0][0]),
                        "meaning": mean, "rank": len(entries) + 1, "key": w, "count": c})
        if len(entries) >= int(CFG["size"] * POOL * 1.5):   # few translated sentences: look further down the list
            break
    rank_of[""] = 0   # particles and endings count as known when judging a sentence
    by_word = collections.defaultdict(list)
    for p, toks, n in pair_toks:
        lems = [t[0] for t in toks] + [""] * max(0, n - len(toks))
        for lem, _, a, b in toks:
            if lem in rank_of and lem:
                by_word[lem].append((p, lems, (a, b)))
    apply_overrides("kor", entries)   # hand-written meanings first, so example sentences match them
    used = set()
    for e in entries:
        best = pick_sentence(by_word.get(e["key"], []), used, rank_of, max_len=20,   # counted in morphemes, not words
                             ok=lambda p, h: sentence_ok("kor", p), meaning=e["meaning"], audio=s_audio)
        if best:
            p, (a, b) = best
            t = p["text"]
            used.add(p["id"])
            e["sentence"] = esc(t[:a]) + "<b>" + esc(t[a:b]) + "</b>" + esc(t[b:])
            e["cloze"] = esc(t[:a]) + '<span class="blank">' + "＿" * max(2, b - a) + "</span>" + esc(t[b:])
            e["sentence_en"] = p["en"]
            e["credit"] = f"Tatoeba #{p['id']} ({p['user']}) / #{p['en_id']} ({p['en_user']})"
            if p["id"] in s_audio:
                e["sent_audio"] = s_audio[p["id"]]
        e.setdefault("credit", "")
        wa = w_audio.get(e["word"])
        if wa:
            e["word_audio"] = wa[0]
        e["tags"] = [f"rank_{(e['rank'] - 1) // 500 + 1}"] + ([e["pos"].replace(" ", "_")] if e["pos"] else [])
    entries = finalize(entries, CFG["size"])
    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Meanings, parts of speech and IPA"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("Kiwi (kiwipiepy)", "https://github.com/bab2min/kiwipiepy", "Apache 2.0",
         "Word segmentation and dictionary forms"),
    ]
    people = set()
    for e in entries:
        if e.get("sent_audio"):
            people.add((e["sent_audio"]["user"], e["sent_audio"]["licence"], "sentence recordings on Tatoeba"))
        if e.get("word_audio"):
            a = e["word_audio"]
            people.add((a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}"))
    return CFG, entries, sources, sorted(people)
