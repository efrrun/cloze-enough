"""Alphabet-script languages (Tagalog, Vietnamese, Spanish, French, German): core vocabulary ranked by frequency in Tatoeba, meanings and IPA from
English Wiktionary (via kaikki.org), example sentences from Tatoeba, audio from Wikimedia Commons and Tatoeba."""
import collections, gzip, json, os, re, unicodedata
import brand, czech, hungarian, persian, romanian
from common import OUT, apply_overrides, load_overrides, word_ok, finalize, POOL, DATA, esc, load_tatoeba, load_tatoeba_audio, load_commons_audio, pick_sentence, sentence_ok, english_profile, best_meaning, EnglishStats, gloss_score

CFGS = {
    "tgl": {"code": "tgl", "name": "Tagalog", "title": brand.deck_title("Tagalog", "Core 2000"),
            "file": brand.file_name("Tagalog", "Core 2000"), "template": "Alphabet", "bcp47": "tl", "size": 2000, "multi": False},
    "vie": {"code": "vie", "name": "Vietnamese", "title": brand.deck_title("Vietnamese", "Core 2000"),
            "file": brand.file_name("Vietnamese", "Core 2000"), "template": "Alphabet", "bcp47": "vi", "size": 2000, "multi": True},
    "spa": {"code": "spa", "name": "Spanish", "title": brand.deck_title("Spanish", "Core 2000"),
            "file": brand.file_name("Spanish", "Core 2000"), "template": "Alphabet", "bcp47": "es", "size": 2000, "multi": False},
    "fra": {"code": "fra", "name": "French", "title": brand.deck_title("French", "Core 2000"),
            "file": brand.file_name("French", "Core 2000"), "template": "Alphabet", "bcp47": "fr", "size": 2000, "multi": False,
            "elision": "fra"},
    "deu": {"code": "deu", "name": "German", "title": brand.deck_title("German", "Core 2000"),
            "file": brand.file_name("German", "Core 2000"), "template": "Alphabet", "bcp47": "de", "size": 2000, "multi": False,
            "keep_case": True},
}
# Medium-priority Alphabet languages (Latin, Cyrillic and Greek script): same builder, product "Core 2000".
for _code, _name, _tag in [("por", "Portuguese", "pt"), ("tur", "Turkish", "tr"), ("nld", "Dutch", "nl"),
                           ("swe", "Swedish", "sv"), ("ind", "Indonesian", "id"), ("rus", "Russian", "ru"),
                           ("swh", "Swahili", "sw"), ("ita", "Italian", "it"), ("pol", "Polish", "pl"),
                           ("ukr", "Ukrainian", "uk"), ("ell", "Greek", "el"), ("hun", "Hungarian", "hu")]:
    CFGS[_code] = {"code": _code, "name": _name, "title": brand.deck_title(_name, "Core 2000"),
                   "file": brand.file_name(_name, "Core 2000"), "template": "Alphabet", "bcp47": _tag, "size": 2000,
                   "multi": False, "elision": "ita" if _code == "ita" else False}
# Hungarian: over a third of the sentences come from one contributor, mostly untranslated and on few topics
CFGS["hun"]["translated_only"] = True
CFGS["hun"]["list_words"] = True
# Indic languages: Wiktionary's romanisation as the reading, spelling variants merged (see indic_key).
for _code, _name, _tag in [("hin", "Hindi", "hi")]:
    CFGS[_code] = {"code": _code, "name": _name, "title": brand.deck_title(_name, "Core 2000"),
                   "file": brand.file_name(_name, "Core 2000"), "template": "Indic / Brahmic", "bcp47": _tag, "size": 2000,
                   "multi": False, "reading": "roman", "min_count": 1,   # small Tatoeba corpora: rare words count too
                   "list_words": True}
# Persian: spelling and word forms are handled in persian.py; Arabic-script languages after it can add their own module.
CFGS["pes"] = {"code": "pes", "name": "Persian", "title": brand.deck_title("Persian", "Core 2000"),
               "file": brand.file_name("Persian", "Core 2000"), "template": "Right-to-left", "bcp47": "fa", "size": 2000,
               "multi": False, "reading": "roman", "morph": persian}
# Romanian: hyphenated short forms and cedilla spellings are handled in romanian.py.
CFGS["ron"] = {"code": "ron", "name": "Romanian", "title": brand.deck_title("Romanian", "Core 2000"),
               "file": brand.file_name("Romanian", "Core 2000"), "template": "Alphabet", "bcp47": "ro", "size": 2000,
               "multi": False, "spelling": romanian, "min_count": 1}
# Czech: negated verbs, joined short forms and related words are handled in czech.py.
CFGS["ces"] = {"code": "ces", "name": "Czech", "title": brand.deck_title("Czech", "Core 2000"),
               "file": brand.file_name("Czech", "Core 2000"), "template": "Alphabet", "bcp47": "cs", "size": 2000,
               "multi": False, "spelling": czech}
# French elided forms (l'homme, j'ai, qu'il): the clitic is split off and counted as its full word.
ELISIONS = {
    "fra": {"l'": "le", "d'": "de", "j'": "je", "qu'": "que", "n'": "ne", "s'": "se", "c'": "ce", "m'": "me",
            "t'": "te", "jusqu'": "jusque", "lorsqu'": "lorsque", "puisqu'": "puisque", "quoiqu'": "quoique"},
    # Italian: l'acqua, un'altra, dell'anno
    "ita": {"l'": "lo", "un'": "una", "dell'": "della", "all'": "alla", "nell'": "nella", "dall'": "dalla",
            "sull'": "sulla", "quell'": "quello", "c'": "ci", "d'": "di", "s'": "si", "m'": "mi", "t'": "ti", "v'": "vi"},
}
ELISION_RES = {k: re.compile(r"^(" + "|".join(sorted((re.escape(x) for x in d), key=len, reverse=True)) + r")(.+)$")
               for k, d in ELISIONS.items()}
SKIP_POS = {"name", "character", "symbol", "prefix", "suffix", "infix", "circumfix", "affix", "punct",
            "proverb", "phrase", "romanization", "abbrev", "letter", "num_symbol", "contraction"}
SKIP_TAGS = {"obsolete", "archaic", "rare", "dated", "misspelling", "nonstandard", "Internet", "slang", "vulgar",
             "humorous", "derogatory", "offensive", "pejorative", "dialectal", "euphemistic"}
POS_NAMES = {"noun": "noun", "verb": "verb", "adj": "adjective", "adv": "adverb", "pron": "pronoun",
             "prep": "preposition", "conj": "conjunction", "intj": "interjection", "particle": "particle",
             "num": "number", "det": "determiner", "classifier": "classifier", "postp": "postposition"}
BAD_FORM_TAGS = {"romanization", "canonical", "Baybayin", "alternative", "obsolete", "abbreviation", "archaic",
                 "dialectal", "nonstandard", "misspelling", "table-tags", "inflection-template", "class"}
FORM_GLOSS = re.compile(r"^(?!(?:a|an|the|any|some|one)\b)(?:[\w-]+ )+(?:form|mood|aspect|tense|participle|infinitive|gerund|plural|singular) of "
                        r"([^\W\d_]+(?:[-' ][^\W\d_]+)*)\s*$", re.I | re.U)
# Indic vowel signs, viramas and nuktas are combining marks, which \w leaves out: they are part of the word (की, not क).
MARKS = "".join(chr(c) for c in range(0x0900, 0x0E00) if unicodedata.category(chr(c)) in ("Mn", "Mc"))
LETTER = rf"(?:[^\W\d_]|[{MARKS}][\u200c\u200d]?)"
WORD_RE = re.compile(rf"{LETTER}+(?:[-'’\u200c\u200d]{LETTER}+)*", re.U)   # joiners: Persian می‌روم
NUKTA_GLOSS = re.compile(rf"^nuq?taless form of ({LETTER}+(?:[ -]{LETTER}+)*)", re.I)   # खरीदना: 'nuqtaless form of ख़रीदना (xarīdnā)'
JOINERS = re.compile(rf"(?<=[{MARKS}])[\u200c\u200d]")      # invisible, and used inconsistently: क्‍या = क्या
# Glosses that only name another word: 'active of beri', 'dative of ben', 'synonym of tidak',
# 'active nonfinite form of τρώω (tróo)', 'second-person singular simple of mi'. The card shows that
# word's own meaning instead (resolve_ref_glosses); the word itself stays a card of its own.
REF_GLOSS = re.compile(r"^(?:[\w-]+ )*(?:active|passive|dative|accusative|genitive|locative|ablative|instrumental|"
                       r"reciprocal|causative|synonym|simple|single-possession|form) of "
                       r"([^\W\d_]+)(?:\s*\([^)]*\))?\s*$", re.I | re.U)


TURKISH_CASE = False   # set by build() for Turkish: I and İ lower-case to ı and i
SPELLING = None        # set by build(): spelling variants and joined words (romanian.py)
MORPH = None           # set by build(): a language's own spelling and word-form rules (persian.py)


def norm(s):
    s = unicodedata.normalize("NFC", s)
    if TURKISH_CASE:
        s = s.replace("I", "ı").replace("İ", "i")
    elif "İ" in s:
        s = s.replace("İ", "i")
    s = JOINERS.sub("", s.lower().replace("’", "'"))
    if SPELLING:
        s = SPELLING.fold(s)
    return MORPH.fold(s) if MORPH else s


def indic_key(w):
    """Spellings of one Hindi word that differ only in marks people often leave out: ज़रूरत / जरूरत, माँ / मां."""
    return re.sub("(?<=[कखगजफ])\u093c", "", w).replace("\u0901", "\u0902")


def romanisation(entry):
    """'ghar' for घर, from the dictionary entry."""
    for f in entry.get("forms", []):
        if "romanization" in f.get("tags", []) and f.get("form"):
            return f["form"]
    for h in entry.get("head_templates", []):
        m = re.search(r"\(([^()]*[^\W\d_][^()]*)\)", h.get("expansion", ""))
        if m:
            return m.group(1).split(",")[0].strip()
    return ""


def load_wikt(code):
    lemmas = collections.defaultdict(list)   # word -> [entry]
    form2lemma = {}
    with gzip.open(os.path.join(DATA, "wiktionary", f"{code}.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            w = norm(e.get("word", ""))
            if not w or e.get("pos") in SKIP_POS or "\u0640" in e["word"]:      # ـ marks an affix entry: دیـ
                continue
            good = []
            for s in e.get("senses", []):
                if s.get("form_of") or s.get("alt_of"):
                    tgt = (s.get("form_of") or s.get("alt_of"))[0].get("word")
                    if tgt:
                        form2lemma.setdefault(w, norm(tgt))
                    continue
                if set(s.get("tags", [])) & SKIP_TAGS:
                    continue
                gl = [g for g in s.get("glosses", []) if g]
                fm = (FORM_GLOSS.match(gl[-1]) or NUKTA_GLOSS.match(gl[-1])) if gl else None
                if fm:      # 'ligatured form of tao', 'imperative mood of dumating': an inflection, not a meaning
                    form2lemma.setdefault(w, norm(fm.group(1)))
                    continue
                if code == "hun" and gl:
                    if hungarian.possessor(gl[-1]):
                        form2lemma.setdefault(w, norm(hungarian.possessor(gl[-1])))
                        continue
                    gl[-1] = hungarian.plain_gloss(gl[-1])
                if gl and gl[-1]:
                    good.append(gl[-1])
            if good:
                e["_glosses"] = good
                lemmas[w].append(e)
            for fm in e.get("forms", []):
                f_ = norm(fm.get("form", ""))
                tags = set(fm.get("tags", []))
                if not f_ or f_ == w or " " in f_ or not tags or tags & BAD_FORM_TAGS or (MORPH and " " in w):
                    continue
                form2lemma.setdefault(f_, w)
    resolve_ref_glosses(lemmas)
    return lemmas, form2lemma


def resolve_ref_glosses(lemmas):
    """Replace each gloss that only names another word with that word's first real gloss, or drop it
    when that word has none. An entry left with nothing keeps its original glosses."""
    def own(w, verb=False):
        real = [g for e in lemmas.get(w, []) for g in e["_glosses"] if not REF_GLOSS.match(g)]
        if verb:   # 'active of beri': beri is also 'berry', so take its verb sense ('to give') when it has one
            real = [g for g in real if g.lower().startswith("to ")] or real
        return real[0] if real else None

    for w, ents in lemmas.items():
        for e in ents:
            out = []
            for g in e["_glosses"]:
                m = REF_GLOSS.match(g)
                verb = bool(m) and re.search(r"\b(?:active|passive|reciprocal|causative|nonfinite)\b", g, re.I) is not None
                tgt = own(norm(m.group(1)), verb) if m and norm(m.group(1)) != w else None
                if not m:
                    out.append(g)
                elif tgt and tgt not in out:
                    out.append(tgt)
            e["_glosses"] = out or e["_glosses"]


def split_elision(toks, lang):
    out = []
    for t in toks:
        m = ELISION_RES[lang].match(t)
        out.extend([m.group(1), m.group(2)] if m else [t])
    return out


def tokens(text, multi, vocab, maxn=4, elision=False):
    """Single words, or for Vietnamese greedy longest match of up to maxn syllables against the dictionary."""
    toks = [norm(t) for t in WORD_RE.findall(text)]
    if elision:
        toks = split_elision(toks, elision)
    if SPELLING:
        toks = [x for t in toks for x in SPELLING.split(t, vocab)]
    if not multi:
        return toks
    out, i = [], 0
    while i < len(toks):
        for n in range(min(maxn, len(toks) - i), 0, -1):
            cand = " ".join(toks[i:i + n])
            if n == 1 or cand in vocab:
                out.append(cand); i += n
                break
    return out


def proper_nouns(all_sents, elision=False, min_mid=5, share=0.6):
    """Tokens that are nearly always capitalised in the middle of a sentence: names (Tatoeba's Sami, Ziri, Skura,
    Juan), places (China, San Diego, Boston). Counting them would teach Spanish china 'porcelain' from 'China'."""
    mid, cap = collections.Counter(), collections.Counter()
    for text, _ in all_sents.values():
        for m in WORD_RE.finditer(text):
            before = text[:m.start()].rstrip(" \"'“”«»„‘’()¿¡-–—")
            if not before or before[-1] in ".!?:…":
                continue                      # sentence-initial: capital letter says nothing
            raw = m.group()
            if elision:                       # l'Italie, dell'Italia: look at the word after the clitic
                em = ELISION_RES[elision].match(norm(raw))
                if em:
                    raw = raw[len(raw) - len(em.group(2)):]
            t = norm(raw)
            mid[t] += 1
            if raw[:1].isupper():
                cap[t] += 1
    return {t for t, n in mid.items() if n >= min_mid and cap[t] >= share * n}


def load_form_overrides(code):
    """overrides/<code>_forms.tsv: token<TAB>base word, for tokens the automatic choice gets wrong.
    Base word '-' drops the token; the token itself as base word keeps it as its own word."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", f"{code}_forms.tsv")
    out = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            p = line.rstrip("\n").split("\t")
            if len(p) >= 2 and not line.startswith("#"):
                out[norm(p[0])] = norm(p[1])
    return out


def find_span(text, surface):
    """Where the token occurs in the sentence (start, end), or None."""
    pat = MORPH.span_pattern(surface) if MORPH else re.escape(surface).replace(r"\ ", r"\s+").replace("'", "['’]")
    end = "" if surface.endswith("'") else rf"(?!{LETTER})"   # elided clitic: l' is followed by a letter
    m = re.search(rf"(?<![^\W\d_])(?<![{MARKS}])" + pat + end, unicodedata.normalize("NFC", text), re.I | re.U)
    return m.span() if m else None


def short_meaning(glosses):
    out = []
    for g in glosses:
        g = re.sub(r"\s*\([^)]{25,}\)", "", g).strip(" ;,.")
        if g and g.lower() not in (x.lower() for x in out):
            out.append(g)
        if len("; ".join(out)) > 80:
            break
    m = "; ".join(out[:3])
    return m if len(m) <= 110 else m[:107].rsplit(" ", 1)[0] + "…"


def translated_names(pairs, lemmas, form2lemma, share=0.6, cover=0.2):
    """Names in a script without capitals: tokens whose translations nearly always hold the same capitalised word
    (تام 'Tom') and which make up a good part of that word's uses (so not زندان 'prison', which Tom is often in),
    unless the dictionary meaning has that word too (فارسی 'Persian')."""
    caps, seen, total, lower = collections.defaultdict(collections.Counter), collections.Counter(), collections.Counter(), collections.Counter()
    for p in pairs:
        words = set(re.findall(r"[A-Za-z]+", p["en"]))
        en = {w for w in words if re.match(r"[A-Z][a-z]", w)}
        total.update(en)
        lower.update(w for w in words if w.islower())
        for t in set(tokens(p["text"], False, None)):
            seen[t] += 1
            caps[t].update(en)
    out = set()
    for t, n in seen.items():
        if n < 5 or not caps[t]:
            continue
        w, c = caps[t].most_common(1)[0]
        glosses = " ".join(g for x in (t, form2lemma.get(t)) for e in lemmas.get(x, []) for g in e["_glosses"]).lower()
        if c >= share * n and c >= cover * total[w] and lower[w.lower()] < 0.05 * total[w] and w.lower() not in glosses \
                and not t.endswith("ها"):
            out.add(t)
    return out


def add_own_entries(code, lemmas):
    """Common words the dictionary lacks (اینترنت 'internet') come from overrides/<code>.tsv, meaning and reading included."""
    for w, (meaning, pos, _) in load_overrides(code).items():
        if norm(w) not in lemmas:
            code_pos = next((k for k, v in POS_NAMES.items() if v == pos), pos or "noun")
            lemmas[norm(w)].append({"word": w, "pos": code_pos, "_glosses": [re.sub(r"\s*\([^)]*\)", "", meaning)]})


def add_word_forms(code, pairs, lemmas, form2lemma, raw):
    """Languages with a word-form module (MORPH): link sentence tokens to dictionary words, drop names, and write
    out/<code>/unmatched.tsv, the commonest tokens no dictionary word was found for."""
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    keep = set(load_overrides(code)) | {t for t, b in load_form_overrides(code).items() if b != "-"}
    names = translated_names(pairs, lemmas, form2lemma) - {norm(k) for k in keep}
    for t in names:
        raw.pop(t, None)
    with open(os.path.join(d, "names.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(names)) + "\n")
    verbs = {w for w, es in lemmas.items() if " " not in w and any(e.get("pos") == "verb" for e in es)}
    forms = MORPH.verb_forms(verbs)
    joined = {}                          # هیچکس = هیچ‌کس = هیچ کس, آنها = آن‌ها
    for w in lemmas:
        joined.setdefault(re.sub("[ \u200c]", "", w), w)
    fixed = load_form_overrides(code)
    own = {t for t, b in fixed.items() if b == t}
    for t in raw:
        if t in own:
            form2lemma.pop(t, None)
            continue
        if t in forms:
            form2lemma[t] = forms[t]
            continue
        if t in lemmas:                  # its own word, but -ی can also be 'a': مردی 'a man' / 'manliness'
            if form2lemma.get(t) not in lemmas and t.endswith("ی") and t[:-1] in lemmas and raw[t[:-1]] >= raw[t]:
                form2lemma[t] = t[:-1]
            continue
        if form2lemma.get(t) in lemmas:
            continue
        if joined.get(t.replace("\u200c", ""), t) != t:
            form2lemma[t] = joined[t.replace("\u200c", "")]
            continue
        once = MORPH.bases(t)
        for b, sure in once + [(b2, s1 and s2) for b1, s1 in once for b2, s2 in MORPH.bases(b1)]:
            b = fixed.get(b) or (b if b in lemmas else forms.get(b) or form2lemma.get(b))   # دستانش > دستان > دست
            if b in lemmas and (sure or raw[b] >= raw[t]):
                form2lemma[t] = b
                break
    with open(os.path.join(d, "unmatched.tsv"), "w", encoding="utf-8") as f:
        left = [(t, n) for t, n in raw.most_common() if t not in lemmas and form2lemma.get(t) not in lemmas]
        total = sum(raw.values())
        f.write(f"# {sum(n for _, n in left)} of {total} running words not matched; {len(verbs)} verbs\n")
        f.writelines(f"{t}\t{n}\n" for t, n in left[:600])


def build(code):
    if code == "hun" and not load_overrides(code):
        raise FileNotFoundError("overrides/hun.tsv is missing. It holds most of the deck's meanings, so it is not in the public repo.")
    global TURKISH_CASE, MORPH, SPELLING
    TURKISH_CASE = code in ("tur", "aze")
    cfg = CFGS[code]
    MORPH, SPELLING = cfg.get("morph"), cfg.get("spelling")
    multi = cfg["multi"]
    el = cfg.get("elision", False)
    lemmas, form2lemma = load_wikt(code)
    if el:
        for k, v in ELISIONS[el].items():
            form2lemma.setdefault(k, v)
    pairs, all_sents = load_tatoeba(code)
    indic = cfg["template"] == "Indic / Brahmic"
    if indic:
        for p in pairs:
            t = JOINERS.sub("", unicodedata.normalize("NFC", p["text"]))
            p["text"] = re.sub(r"\s*(?:[।|]|\sI)$", "।", t.rstrip())   # full stops typed as | or I
    if MORPH:
        add_own_entries(code, lemmas)
        for p in pairs:
            p["text"] = MORPH.clean(p["text"])
        all_sents = {k: (MORPH.clean(t), u) for k, (t, u) in all_sents.items()}
        spellings = collections.Counter(w for t, _ in all_sents.values() for w in re.findall(r"[^\W\d_\u064b][\w\u064b-\u0655\u200c]*", t))
    if SPELLING:
        add_own_entries(code, lemmas)
    vocab = set(lemmas) | set(form2lemma)
    if SPELLING:
        plain = SPELLING.unmarked_words(vocab)
        all_sents = {k: (SPELLING.clean(t), u) for k, (t, u) in all_sents.items()}
        all_sents = {k: (t, u) for k, (t, u) in all_sents.items()
                     if not SPELLING.typed_without_marks(t, tokens(t, multi, vocab), plain)}
        pairs = [{**p, "text": all_sents[p["id"]][0]} for p in pairs if p["id"] in all_sents]
    raw = collections.Counter()
    counted = {p["id"] for p in pairs} if cfg.get("translated_only") else all_sents
    for sid, (text, _) in all_sents.items():
        if sid in counted:
            raw.update(tokens(text, multi, vocab, elision=el))
    # names and places are not vocabulary (German capitalises every noun, Vietnamese splits names into syllables)
    if not multi and not cfg.get("keep_case"):
        keep = set(load_overrides(code)) | {t for t, b in load_form_overrides(code).items() if b != "-"}
        names = proper_nouns(all_sents, el) - keep
        for t in names:
            raw.pop(t, None)
            lemmas.pop(t, None)
            form2lemma.pop(t, None)
        print(f"{code}: {len(names)} capitalised tokens treated as names (list in out/{code}/names.txt)")
        os.makedirs(os.path.join(OUT, code), exist_ok=True)
        with open(os.path.join(OUT, code, "names.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(sorted(names)) + "\n")
    if indic:
        # खरीदी is a form of खरीदना, itself only a spelling of ख़रीदना: follow the chain to a word with a meaning
        for t, b in list(form2lemma.items()):
            for _ in range(3):
                if b in lemmas or b not in form2lemma:
                    break
                b = form2lemma[b]
            form2lemma[t] = b
        # a spelling the dictionary lacks counts as the listed spelling that differs only in nukta or nasal mark
        by_key = {}
        for w in sorted(vocab, key=lambda w: (w not in lemmas, -raw[w])):
            by_key.setdefault(indic_key(w), w)
        for t in raw:
            if t not in vocab and indic_key(t) in by_key:
                w = by_key[indic_key(t)]
                form2lemma[t] = w if w in lemmas else form2lemma[w]
    if MORPH:
        add_word_forms(code, pairs, lemmas, form2lemma, raw)
    linked = SPELLING.link_forms(raw, lemmas, form2lemma, load_form_overrides(code)) if SPELLING else set()
    if code == "hun":
        add_own_entries(code, lemmas)
        missing = hungarian.link(raw, lemmas, form2lemma)
        with open(os.path.join(OUT, code, "missing_verbs.tsv"), "w", encoding="utf-8") as f:
            for w, c in sorted(missing.items(), key=lambda x: -sum(x[1].values()))[:400]:
                f.write(f"{w}\t{sum(c.values())}\t{' '.join(t for t, _ in c.most_common(5))}\n")
    if code == "tgl":
        # the linker -ng attaches to vowel-final words: pong = po + ng, kong = ko + ng
        # and n-final words take -g: taong = taon + g ("ilang taong gulang"), which can also be tao + ng
        for t in list(raw):
            if not t.endswith("ng"):
                continue
            bases = [b for b in (t[:-2], t[:-1]) if len(b) >= 2 and b in lemmas and b[-1] in ("aeiou" if b == t[:-2] else "n")]
            if bases and sum(raw[b] for b in bases) >= 3 * raw[t]:
                form2lemma[t] = max(bases, key=lambda b: raw[b])
                lemmas.pop(t, None)
    # A token can be a dictionary word and also a form of another word: French est ('east' / 'is'), German einen
    # ('to unite' / 'a'), Spanish casa ('house' / 'marries'). Decide by how its sentences are translated.
    amb = {t for t in raw if t in lemmas and form2lemma.get(t) in lemmas and form2lemma[t] != t and raw[t] >= 3}
    prefer_form = {t for t, b in load_form_overrides(code).items() if b not in ("-", t)} | linked
    if amb:
        tok_pairs = collections.defaultdict(list)
        for p in pairs:
            for t in set(tokens(p["text"], multi, vocab, elision=el)) & amb:
                if len(tok_pairs[t]) < 300:
                    tok_pairs[t].append(p)
        st = EnglishStats(pairs)
        for t in amb:
            prof = english_profile(tok_pairs.get(t, []), st)
            own = max((gloss_score(g, prof) for e in lemmas[t] for g in e["_glosses"]), default=0)
            tgt = max((gloss_score(g, prof) for e in lemmas[form2lemma[t]] for g in e["_glosses"]), default=0)
            if tgt > own:
                prefer_form.add(t)
    hand = load_overrides(code)
    for t, target in load_form_overrides(code).items():
        if target == "-":            # not a word to teach (e.g. the name Maria read as a form of German Mare)
            form2lemma.pop(t, None)
            lemmas.pop(t, None)
            prefer_form.discard(t)
        elif target == t and t not in lemmas and t in hand:   # a word the dictionary lacks (Hindi चाहिए 'should')
            lemmas[t].append({"word": t, "_glosses": [hand[t][0]], "pos": hand[t][1],
                              "forms": [{"form": hand[t][2], "tags": ["romanization"]}]})
            prefer_form.discard(t)
        elif target == t:            # the token is its own word, not a form of another (German ein)
            prefer_form.discard(t)
        else:
            form2lemma[t] = target

    def lemma_of(t):
        return form2lemma.get(t) if t in prefer_form or t not in lemmas else t

    cnt = collections.Counter()
    surfaces = collections.defaultdict(collections.Counter)
    for t, n in raw.items():
        lem = lemma_of(t)
        if lem in lemmas:
            cnt[lem] += n
            surfaces[lem][t] += n
    # which translated sentences contain each word (used to pick the right sense and the example)
    pair_toks = []
    pairs_by_lemma = collections.defaultdict(list)
    for p in pairs:
        toks = tokens(p["text"], multi, vocab, elision=el)
        lem_toks = [lemma_of(t) or t for t in toks]
        pair_toks.append((p, toks, lem_toks))
        for lt in set(lem_toks):
            if lt in lemmas:
                pairs_by_lemma[lt].append(p)
    stats = EnglishStats(pairs)
    entries, rank_of, source = [], {}, {}          # source: the dictionary's own reading, for review
    for w, c in cnt.most_common():
        if not word_ok(code, w):
            continue
        if c < int(os.environ.get("MINCOUNT", cfg.get("min_count", 3))):
            break
        ents = lemmas[w]
        prof = english_profile(pairs_by_lemma.get(w, []), stats)
        mean, idx = best_meaning([e["_glosses"] for e in ents], prof)
        if not mean:
            continue
        main = ents[idx]
        ipa = next((s["ipa"] for s in main.get("sounds", []) if s.get("ipa")), "") or \
              next((s["ipa"] for e in ents for s in e.get("sounds", []) if s.get("ipa")), "")
        if cfg.get("reading") == "roman":
            ipa = romanisation(main) or next((x for x in map(romanisation, ents) if x), "")
            if MORPH:
                source[w] = f"{ipa} | " + " ".join(s["ipa"] + str(s.get("tags", "")) for s in main.get("sounds", []) if s.get("ipa"))[:200]
                ipa = MORPH.from_ipa(main.get("sounds", []), w) or MORPH.roman(ipa, w)
        rank_of[w] = len(entries) + 1
        # German: show nouns capitalised (Haus, not haus); the lower-case form stays the key
        # Persian: of the dictionary's spellings (تأثیر, تاثیر), the one the sentences use most
        shown = main.get("word", w) if (cfg.get("keep_case") or MORPH) and norm(main.get("word", "")) == w else w
        if code == "ces":
            shown = czech.CAPITAL.get(w, w)
        if MORPH:
            shown = max((MORPH.modern(e["word"]) for e in ents), key=lambda x: (spellings[x], x == MORPH.modern(main["word"])))
        entries.append({"word": shown, "reading": ipa, "pos": POS_NAMES.get(main.get("pos"), main.get("pos", "")),
                        "meaning": mean, "rank": len(entries) + 1, "key": w, "count": c})
        if len(entries) >= int(cfg["size"] * POOL):
            break
    # sentences
    s_audio = load_tatoeba_audio(code)
    w_audio = load_commons_audio(code)
    by_word = collections.defaultdict(list)
    for p, toks, lem_toks in pair_toks:
        for t, lt in zip(toks, lem_toks):
            if lt in rank_of and not (code == "ces" and t != lt and czech.negated(t)):   # nemám counts as mít but is no example of it
                by_word[lt].append((p, lem_toks, t))
    multi_vocab = {w for w in lemmas if " " in w}
    if indic:     # के लिए, के साथ, की तरफ़: the postposition is taught as its own word, so these don't rule a sentence out
        multi_vocab = {w for w in multi_vocab if w.split(" ")[0] not in ("के", "की", "से")}

    if MORPH:     # به خاطر, کار کردن: phrases with a preposition or a verb don't rule a sentence out
        multi_vocab |= {w.replace("\u200c", " ") for w in lemmas if "\u200c" in w}     # پیش بینی = پیش‌بینی 'forecast', not بینی 'nose'
        multi_vocab = {w for w in multi_vocab if not MORPH.phrase(w)}

    noun_mid = [False]

    def ok(p, surface):
        """No rude sentences, and the word must not be part of a longer dictionary word around it
        (Vietnamese sổ inside cửa sổ 'window', đông inside ngủ đông 'hibernate')."""
        if not sentence_ok(code, p) or (MORPH and "(" in p["text"]):     # او(زن): notes for the translator
            return False
        span = find_span(p["text"], surface)
        if not span:
            return False
        if noun_mid[0]:
            # German nouns: prefer a capitalised use mid-sentence, since at the start of a sentence
            # 'Versuch' nicht... / 'Versuche nicht...' is the verb versuchen, not the noun Versuch
            before_txt = p["text"][:span[0]].rstrip(" \"'“”«»„‘’()-–—")
            if not before_txt or before_txt[-1] in ".!?:…" or not p["text"][span[0]].isupper():
                return False
        t = unicodedata.normalize("NFC", p["text"])
        before = [norm(x) for x in WORD_RE.findall(t[:span[0]])][-2:]
        after = [norm(x) for x in WORD_RE.findall(t[span[1]:])][:2]
        mid = [norm(x) for x in WORD_RE.findall(t[span[0]:span[1]])]
        ws = before + mid + after
        lo, hi = len(before), len(before) + len(mid)          # the word's own position in ws
        for i in range(len(ws)):
            for j in range(i + 2, min(len(ws), i + 4) + 1):
                if (i, j) != (lo, hi) and i < hi and j > lo and " ".join(ws[i:j]) in multi_vocab:
                    return False   # a longer or overlapping dictionary word: mở [cửa sổ], cửa [sổ]
        return True

    apply_overrides(code, entries)   # hand-written meanings first, so example sentences match them
    used = set()
    for e in entries:
        noun_mid[0] = bool(cfg.get("keep_case")) and e["word"][:1].isupper()
        best = pick_sentence(by_word.get(e["key"], []), used, rank_of, max_len=12, ok=ok, meaning=e["meaning"], audio=s_audio)
        if not best and noun_mid[0]:
            noun_mid[0] = False
            best = pick_sentence(by_word.get(e["key"], []), used, rank_of, max_len=12, ok=ok, meaning=e["meaning"], audio=s_audio)
        if not best and MORPH:     # a small corpus: share a sentence rather than lose a common word
            best = pick_sentence(by_word.get(e["key"], []), set(), rank_of, max_len=12, ok=ok, meaning=e["meaning"], audio=s_audio)
        if best:
            p, surface = best
            m = find_span(p["text"], surface)
            if m:
                used.add(p["id"])
                t = unicodedata.normalize("NFC", p["text"])
                a, b = m
                e["sentence"] = esc(t[:a]) + "<b>" + esc(t[a:b]) + "</b>" + esc(t[b:])
                e["cloze"] = esc(t[:a]) + '<span class="blank">' + "_" * max(3, b - a) + "</span>" + esc(t[b:])
                e["sentence_en"] = p["en"]
                e["credit"] = f"Tatoeba #{p['id']} ({p['user']}) / #{p['en_id']} ({p['en_user']})"
                if p["id"] in s_audio:
                    e["sent_audio"] = s_audio[p["id"]]
        e.setdefault("credit", "")
        wa = w_audio.get(e["word"]) or w_audio.get(e["key"]) or w_audio.get(e["word"].capitalize())
        if wa:
            e["word_audio"] = wa[0]
        e["tags"] = [f"rank_{(e['rank'] - 1) // 500 + 1}"] + ([e["pos"].replace(" ", "_")] if e["pos"] else [])
    entries = finalize(entries, cfg["size"])
    if SPELLING or cfg.get("list_words"):       # the deck's own words, for fetch_data.py to look up recordings of
        os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)
        with open(os.path.join(DATA, "wanted", f"{code}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(e["key"] for e in entries if " " not in e["key"]) + "\n")
    # for reviewing the word list: which sentence tokens were counted as each word
    os.makedirs(os.path.join(OUT, code), exist_ok=True)
    with open(os.path.join(OUT, code, "word_forms.tsv"), "w", encoding="utf-8") as f:
        f.write("rank\tword\tcount\ttokens counted\n")
        for e in entries:
            f.write(f"{e['rank']}\t{e['word']}\t{cnt[e['key']]}\t" +
                    " ".join(f"{t}:{n}" for t, n in surfaces[e["key"]].most_common(6)) + ("\t" + source[e["key"]] if source.get(e["key"]) else "") + "\n")
    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Meanings, parts of speech and IPA"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
    ]
    people = set()
    for e in entries:
        if e.get("sent_audio"):
            people.add((e["sent_audio"]["user"], e["sent_audio"]["licence"], "sentence recordings on Tatoeba"))
        if e.get("word_audio"):
            a = e["word_audio"]
            people.add((a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}"))
    return cfg, entries, sources, sorted(people)
