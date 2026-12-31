"""Tamil: words ranked over children's stories (Pratham Books), film subtitles, Wikipedia, Amazon MASSIVE requests, Tatoeba,
Wiktionary examples and a grammar's example sentences; meanings from English Wiktionary (via kaikki.org).

Tamil strings case endings, tense, person, helper verbs and particles onto the end of a word (வந்துவிட்டானா 'has he come?'),
and joins them with sound changes. Word forms are therefore generated and compared in ISO 15919 letters (iso), where
வந்து + இருந்தான் = வந்திருந்தான் is plainly vantu + iruntāṉ, and counted as their base word. Readings show how a word is
said, with the voiced sounds that Tamil spelling leaves out: puttagam, not puttakam (see roman)."""
import collections, csv, functools, gzip, json, os, re, unicodedata
import brand
from common import OUT, DATA, POOL, EnglishStats, apply_overrides, best_meaning, blocked_ids, english_profile, esc, \
    finalize, gloss_score, load_commons_audio, load_overrides, load_tatoeba, load_tatoeba_audio, meaning_words, \
    sentence_ok, word_ok
from lang_wikt import POS_NAMES, SKIP_POS, SKIP_TAGS

CFG = {"code": "tam", "name": "Tamil", "title": brand.deck_title("Tamil", "Core 2000"),
       "file": brand.file_name("Tamil", "Core 2000"), "template": "Indic / Brahmic", "bcp47": "ta", "size": 2000,
       "sentence_note": "each card names the source of its sentence: a Tatoeba number and contributor, a Pratham Books story with its "
                        "author and translator, a Wiktionary entry, a Wikipedia or MASSIVE number, or a sentence of the "
                        "Modern Written Tamil Treebank. Where a source had no close English translation, Cloze Enough wrote one."}
# How much each kind of text counts towards a word's frequency, whatever its size.
WEIGHTS = {"pb": 0.30, "subs": 0.30, "short": 0.17, "wiki": 0.13, "massive": 0.10}
GROUP = {"tatoeba": "short", "wikt": "short", "mwtt": "short"}
SOURCE_COST = {"tatoeba": 0, "wikt": 0, "pb": 1, "mwtt": 2, "massive": 4, "wiki": 5}      # example sentences: everyday Tamil first
TAMIL = re.compile(r"[\u0b80-\u0bff]+")

# ------------------------------------------------------------------ letters
CONS = dict(zip("க ங ச ஞ ட ண த ந ப ம ய ர ல வ ழ ள ற ன ஜ ஷ ஸ ஹ ஶ".split(),
                "k ṅ c ñ ṭ ṇ t n p m y r l v ḻ ḷ ṟ ṉ j ṣ s h ś".split()))
VOWELS = dict(zip("அ ஆ இ ஈ உ ஊ எ ஏ ஐ ஒ ஓ ஔ".split(), "a ā i ī u ū e ē ai o ō au".split()))
SIGNS = dict(zip("ா ி ீ ு ூ ெ ே ை ொ ோ ௌ".split(), "ā i ī u ū e ē ai o ō au".split()))
V = "aāiīuūeēoō"


def nfc(s):
    return unicodedata.normalize("NFC", s).replace("\u200c", "").replace("\u200d", "")


def iso(word):
    """'vantāṉ' for வந்தான்; digits of the alphabet map one to one, so this is only another way of writing the word."""
    out, w = [], nfc(word)
    for i, c in enumerate(w):
        if c in CONS:
            nxt = w[i + 1:i + 2]
            out.append(CONS[c] + ("" if nxt == "்" or nxt in SIGNS else "a"))
        elif c in VOWELS:
            out.append(VOWELS[c])
        elif c in SIGNS:
            out.append(SIGNS[c])
        elif c == "ஃ":
            out.append("ḵ")
    return "".join(out)


STOPS = {"k": "g", "c": "s", "ṭ": "ḍ", "t": "d", "p": "b"}


def roman(word, voiced=False):
    """How the word is said. A single k, ṭ, t, p between vowels or after a nasal, r, l or y is voiced (g, ḍ, d, b), c is s
    (j after a nasal); double ones are not. voiced: a loan word that starts with g, j, d or b (பஸ் bas)."""
    s = iso(word).replace("ḵp", "f").replace("ḵ", "h").replace("kṣ", "KS")
    out, i = "", 0
    while i < len(s):
        c, prev, nxt = s[i], s[i - 1] if i else "", s[i + 1:i + 2]
        if c == "ṟ" and nxt == "ṟ":
            out += "tr"; i += 2; continue
        if c == "ṉ" and nxt == "ṟ":
            out += "ndr"; i += 2; continue
        if c in STOPS:
            if nxt == c:
                out += {"c": "chch"}.get(c, c + c); i += 2; continue
            if not prev:
                out += STOPS[c].replace("s", "j") if voiced else "s" if c == "c" else c
            elif prev in "ṅñṇnm" and c == "c":
                out += "j"
            elif prev in V + "ṅñṇnmṉrlḷḻyv":
                out += STOPS[c]
            else:
                out += "ch" if c == "c" else c
        else:
            out += {"ṅ": "n", "ñ": "n" if nxt in ("c", "j") else "ñ", "ṉ": "n", "ṟ": "r", "ḻ": "zh", "ṣ": "sh", "ś": "sh",
                    "K": "k", "S": "sh"}.get(c, c)
        i += 1
    return out


def starts_voiced(entries):
    for e in entries:
        for s in e.get("sounds", []):
            if re.match(r"[/\[](b|ɡ|g|d͡ʒ|dʒ|d̪|ɖ)", s.get("ipa", "")):
                return True
    return False


# ------------------------------------------------------------------ word forms
CASES = ["ai", "āl", "il", "iṉ", "iṉuṭaiya", "uṭaiya", "uṭaṉ", "ōṭu", "iṭam", "iliruntu", "iṭamiruntu", "ukku", "ukkāka", "ukkuḷ", "iṟku", "iṟkāka",
         "iṉāl", "ōṭa", "oṭa", "ilē", "iṉ", "iṉai", "uḷ", "uḷḷa", "iṉuḷ", "uḷḷē", "iṉmītu", "uṭaṉāṉa", "ilāṉa", "iluḷḷa"]
JOINED = ["āka", "āṉa", "ākiya", "illai", "illāmal", "illāta", "ukkāṉa"]


def join(stem, end):
    """stem + ending with the sound changes of Tamil: elided -u, the glides y and v, a doubled last consonant."""
    if end[0] not in V:
        return [stem + end]
    if stem[-1] not in V:
        short = re.fullmatch(r"[^aāiīuūeēoō]?[aiueo]([^aāiīuūeēoō])", stem)
        return [stem + stem[-1] + end] if short and stem[-1] not in "r" else [stem + end]
    if stem.endswith("u") and len(stem) > 3 and not re.fullmatch(r"[^aāiīuūeēoō]?[aiueo][^aāiīuūeēoō]u", stem):
        return [stem[:-1] + end]
    if stem.endswith("u"):
        return [stem[:-1] + end, stem + "v" + end]
    return [stem + ("y" if stem[-1] in "iīeē" or stem.endswith("ai") else "v") + end]


def noun_forms(n):
    """Case and plural forms: படம், படத்தை, படங்களுக்கு."""
    attributive = set()
    if n.endswith("am") and len(n) > 3:
        sing, plural = n[:-2] + "attu", n[:-2] + "aṅkaḷ"
        attributive = {n[:-1]}                       # குடும்ப வாழ்க்கை 'family life'
    elif re.search(r"[ṭṟ]u$", n) and not re.search(r"(ṭṭ|ṟṟ|ṇṭ|ṉṟ)u$", n) and not re.fullmatch(r"[^aāiīuūeēoō]?[aiueo][ṭṟ]u", n):
        sing, plural = n[:-1] + n[-2] + "u", n + "kaḷ"
    else:
        sing, plural = n, re.sub("ḷkaḷ$", "ṭkaḷ", re.sub("lkaḷ$", "ṟkaḷ", n + "kaḷ"))
    out = {plural, sing, n + "kkaḷ"} | attributive if n.endswith(("u", "ū", "ā", "ō")) else {plural, sing} | attributive
    if n.endswith("ṉ"):
        out.add(n[:-1] + "rkaḷ"); plural2 = n[:-1] + "rkaḷ"
    else:
        plural2 = n + "kkaḷ" if n.endswith(("u", "ū", "ā")) else ""
    for c in CASES:
        for s in {sing, plural, plural2, n if n.endswith("u") else sing} - {""}:
            out |= {x for x in join(s, c)}
    if re.search("([iīeēy]|ai)$", n):
        out |= {n + x for x in ("kku", "kkāka", "kkuḷ", "kkāṉa")}
    out |= {x for c in JOINED for x in join(n, c)}
    return out


PERSON = ["aṉar", "ēṉ", "āy", "āṉ", "āḷ", "ār", "ōm", "īrkaḷ", "ārkaḷ", "atu", "aṉa", "a", "avaṉ", "avaḷ", "avar", "avarkaḷ", "avai", "āṅka", "īṅka", "īr"]
WHEN = ["pōtu", "poḻutu", "piṟaku", "piṉ", "paṭi", "pōla", "vuṭaṉ", "vuṭaṉē", "vaṟṟai", "taṟku", "taṟkāka", "taṟkuḷ", "taṉ", "taṉāl", "tai", "til",
        "tāl", "tiliruntu", "tum", "tā", "tē", "tu", "tuṭaṉ", "tāka", "tillai", "tōṭu", "tukku", "tāṉa", "varkaḷ", "varai", "varkaḷiṉ", "varkaḷukku", "varkaḷai", "varukku", "variṉ", "vaṉukku", "vaṉai",
        "mātiri", "mpōtu", "ppōtu", "ppaṭi", "ppiṟaku", "ppōla", "ppiṉ"]


def verb_forms(table):
    """Forms of one verb, from the principal parts in its Wiktionary table. Returns (all forms, participles, infinitives)."""
    out, part, inf = set(), set(), set()
    for f, tags in table:
        out.add(f)
        if "adjectival" in tags and "participle" in tags:
            if "negative" in tags:
                out |= {f + w for w in WHEN} | {f[:-1] + x for x in ("īrkaḷ", "ē", "īṅka", "u", "avaṉ", "avar")}
            elif "present" in tags and f.endswith("kiṟa"):
                for t in (f[:-1], f[:-2] + "ṉṟ"):
                    out |= {t + p for p in PERSON} | {t + "a" + w for w in WHEN}
            elif "past" in tags:
                out |= {f[:-1] + p for p in PERSON} | {f + w for w in WHEN} | {f[:-1] + "ālum", f[:-1] + "āl"}
                if re.search("[iy]ya$|ṉa$", f):      # சொன்ன, சொல்லிய; போன, போயின
                    out |= {re.sub("ṉa$", "ya", f), re.sub("ṉa$", "ṟṟu", f)}
            else:                                    # future: வரும்
                out |= {f[:-1] + "m" + w for w in ("pōtu", "poḻutu", "paṭi", "pōtē", "pōtellām")} | {f + "pōtu", f[:-1] + "ṅkaḷ"}
        if "adverbial" in tags and "negative" not in tags:
            part.add(f)
        if "infinitive" in tags and "negative" not in tags:
            inf.add(f)
        if "gerund-i" in tags and f.endswith("tu"):        # வருவது
            s = f[:-3]
            out |= {s + p for p in PERSON} | {s + "a" + w for w in WHEN} | {s + "ataṟkāka", s + "ataṟku", s + "ataṉ", s + "atuṇṭu"}
        if "gerund" in tags and f.endswith("tal"):
            out |= {f + x for x in ("ai", "āka", "iṉ", "il", "āṉa", "ukku")}
    for i in inf:
        out |= {i + x for x in ("villai", "villaiyā", "villaiyē", "lām", "ṭṭum", "ṭṭumā", "vē", "vum", "vā", "vēṇṭum", "vēṇṭiya", "vēṇṭiyatu", "vēṇṭiyirukkiṟatu", "vēṇṭiyiruntatu",
                "vēṇṭām", "muṭiyum", "muṭiyātu", "muṭiyavillai", "muṭintatu", "muṭiyumā", "kkūṭātu", "kkūṭiya", "kkūṭum", "villaiyeṉṟāl", "ttāṉ", "ccol", "iyalum", "iyalātu", "vēṇṭumā")}
        if i.endswith("a"):
            s = i[:-1]
            out |= {s + "ā" + x for x in ("ta", "tu", "mal", "viṭṭāl", "tē", "tīrkaḷ", "tīṅka", "tavaṉ", "tavar", "tatu", "ta" + "pōtu", "tatāl")} | {s + "uṅkaḷ", s + "uṅka", s + "ēṉ", s + "avum"}
        out |= {i + "p" + x for x in ("paṭṭa", "paṭṭatu", "paṭum", "paṭukiṟatu", "paṭṭaṉa", "paṭukiṉṟaṉa", "paṭṭār", "paṭukiṟa", "paṭṭu", "paṭukiṟār", "paṭuvatu", "paṭātu", "paṭavillai", "paṭukiṉṟatu", "paṭṭārkaḷ", "paṭukiṉṟa", "paṭa", "paṭalām", "paṭṭāl", "paṭṭiruntatu", "paṭṭuḷḷatu", "paṭṭaṉar")}
    return out, part, inf


AUX = {"iru", "viṭu", "koḷ", "pō", "vā", "vai", "koṭu", "pār", "muṭi", "poṭu", "pōṭu", "kāṭṭu", "koṇṭiru", "aḻu", "tā", "aruḷ", "vēṇṭu", "kūṭu", "toṭaṅku", "ārampi", "cey", "uḷ", "paṭu", "kiṭa", "tolai", "eṭu", "nil", "teri", "aḷi"}
COMPOUND = ["படுத்து", "படு", "இடு", "அளி", "எடு", "கொள்", "விடு", "செய்", "பெறு", "போடு", "கொடு", "பிடி", "அடி", "வை", "ஆகு", "ஊட்டு", "ஆடு"]
CLITICS = ["um", "ē", "ā", "ō", "tāṉ", "ttāṉ", "kūṭa", "āvatu", "āyiṟṟē", "eṉṟu", "eṉṟāl", "ellām"]


def unjoin(t, end):
    """What t can be without a joined ending: வந்தானா minus -ā is வந்தான், அம்மாவும் minus -um is அம்மா."""
    if not t.endswith(end) or len(t) <= len(end) + 1:
        return []
    x = t[:-len(end)]
    if end[0] not in V:
        return [x]
    if x[-1] in V:
        return []
    out = [x, x + "u"]
    if x[-1] in "yv" and x[-2:-1] and x[-2] in V:
        out.insert(0, x[:-1])
    if len(x) > 2 and x[-1] == x[-2]:
        out.append(x[:-1])
    return out


def load_dictionary():
    """entries: {word: [entry]}, forms: {iso form: {base words}}, aux: forms of the helper verbs, parts/infs: {form: {verbs}}"""
    entries, links = collections.defaultdict(list), collections.defaultdict(set)
    forms, parts, infs, helper, examples = (collections.defaultdict(set), collections.defaultdict(set), collections.defaultdict(set), set(), [])
    past, tables = {}, []
    with gzip.open(os.path.join(DATA, "wiktionary", "tam.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            w = nfc(e.get("word", ""))
            for s in e.get("senses", []):
                for x in s.get("examples", []):
                    if x.get("english") and x.get("type") == "example" and not x.get("ref") and "\n" not in x["text"]:
                        examples.append((w, nfc(x["text"]), x["english"]))
            if not TAMIL.fullmatch(w) or not iso(w) or e.get("pos") in SKIP_POS:
                continue
            good = []
            for s in e.get("senses", []):
                tgt = (s.get("form_of") or s.get("alt_of") or [{}])[0].get("word")
                gl = [g for g in s.get("glosses", []) if g]
                if tgt:
                    b = nfc(tgt).split(" ")[0]
                    if b != w and TAMIL.fullmatch(b):
                        links[w].add(b)
                elif gl and not set(s.get("tags", [])) & (SKIP_TAGS | {"uncommon", "poetic", "historical"}):
                    good.append(gl[-1])
            if good:
                entries[w].append(dict(e, _glosses=good))
            table = [(iso(f["form"]), set(f.get("tags", []))) for f in e.get("forms", []) if f.get("source") and TAMIL.fullmatch(nfc(f.get("form", "")))]
            if good or table:
                tables.append((w, e["pos"], table))
            for fm in e.get("forms", []):
                if "alternative" in fm.get("tags", []) and TAMIL.fullmatch(nfc(fm["form"])) and good and not {"in-compounds", "misspelling"} & set(fm["tags"]):
                    links[nfc(fm["form"])].add(w)
                if {"first-person", "past", "singular"} <= set(fm.get("tags", [])) and e["pos"] == "verb":
                    past.setdefault(w, nfc(fm["form"]))
    for w, pos, table in tables:
        i = iso(w)
        own = {i} | {f for f, _ in table}
        if pos == "verb":
            more, p, inf = verb_forms(table)
            own |= more
            if i in AUX:
                helper |= own
            for x in p:
                parts[x].add(w)
            for x in inf:
                infs[x].add(w)
        elif pos in ("noun", "pron", "name", "num"):
            own |= noun_forms(i)
        else:
            own |= {x for c in ("āka", "āṉa") for x in join(i, c)}
        for x in own:
            forms[x].add(w)
    for w, bases in links.items():
        for b in bases:
            if b in entries:
                forms[iso(w)].add(b)
    helper -= {"tu", "a", "i", "u"}
    return entries, forms, parts, infs, {h for h in helper if len(h) > 2}, past, examples


def make_analyser(entries, forms, parts, infs, helper):
    def known(x):
        return [w for w in forms.get(x, ()) if w in entries]

    @functools.lru_cache(None)
    def is_helper(x, depth=0):
        if x in helper:
            return True
        if depth > 2:
            return False
        if x[-1:] in "kctp" and is_helper(x[:-1], depth + 1):
            return True
        if any(is_helper(y, depth + 1) for c in CLITICS for y in unjoin(x, c)):
            return True
        return any(x[:k] in helper and (x[:k] in parts or x[:k] in infs) and tail_ok(x, k, depth) or
                   x[:k] + "u" in parts and x[:k] + "u" in helper and x[k] in V and is_helper(x[k:], depth + 1)
                   for k in range(3, len(x) - 2))

    def tail_ok(x, k, depth):
        r = x[k:]
        return any(is_helper(y, depth + 1) for y in {r, r[1:] if r[0] in "kctpyv" else r} if len(y) > 2)

    @functools.lru_cache(None)
    def analyse(x, depth=0):
        """Base words x can be a form of, the likeliest kind of reading first."""
        out = known(x)
        if out or depth > 3 or len(x) < 3:
            return tuple(out)
        if x[-1] in "kctp" and x[-2] in V:           # வந்துக் கொண்டு: a doubled first letter of the next word
            out = analyse(x[:-1], depth + 1)
            if out:
                return out
        for c in CLITICS:
            for y in unjoin(x, c):
                out = analyse(y, depth + 1)
                if out:
                    return out
        for k in range(len(x) - 3, 2, -1):           # helper verbs: வந்து + விட்டான், செய்ய + மாட்டேன்
            a = x[:k]
            vs = [w for w in (parts.get(a) or infs.get(a) or ()) if w in entries]
            if vs and tail_ok(x, k, 0):
                return tuple(vs)
            vs = [w for w in parts.get(a + "u", ()) if w in entries]
            if vs and x[k] in V and is_helper(x[k:]):
                return tuple(vs)
        for c in JOINED + ["iṉpōtu", "pōla", "mītu", "ppaṟṟi", "mutal", "varai", "ākavum", "tōṟum", "aṟṟa", "eṉṟa", "uḷḷa", "iruntu", "irukkum", "irukkiṟatu"]:
            for y in unjoin(x, c):
                out = known(y)
                if out:
                    return tuple(out)
        return ()
    return analyse


# ------------------------------------------------------------------ names
TA_SOUND = {**dict.fromkeys("kgḵ", "K"), **dict.fromkeys("cjsśṣ", "S"), **dict.fromkeys("ṭt", "T"), "p": "P", "m": "M",
            **dict.fromkeys("nṇṉñṅ", "N"), **dict.fromkeys("rṟ", "R"), **dict.fromkeys("lḷḻ", "L"), "v": "V", "y": "Y"}
EN_SOUND = [("th", "T"), ("ch", "S"), ("sh", "S"), ("ph", "P"), ("ck", "K"), ("x", "KS"), ("q", "K"), ("c(?=[eiy])", "S"),
            ("c", "K"), ("[bfp]", "P"), ("[dt]", "T"), ("[gk]", "K"), ("[jsz]", "S"), ("[vw]", "V"), ("^y", "Y"),
            ("m", "M"), ("n", "N"), ("r", "R"), ("l", "L"), ("[^A-Z]", "")]


def squeeze(s):
    return re.sub(r"(.)\1+", r"\1", s)


def sound(name):
    """Consonants of an English name, roughly as Tamil writes them: 'TM' for Tom, 'MR' for Mary."""
    s = name.lower()
    for a, b in EN_SOUND:
        s = re.sub(a, b, s)
    return ("A" if name[0].lower() in "aeiou" else "") + squeeze(s)


def sound_ta(word):
    w = iso(word)
    return ("A" if w[:1] in V else "") + squeeze("".join(TA_SOUND.get(c, "") for c in w))


def sounds_like(name, word):
    """The Tamil word is the name, maybe with a case ending or clitic: டாமின் 'Tom's'."""
    return word.startswith(name) and len(word) - len(name) <= 2


# ------------------------------------------------------------------ build
def tsv(name):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", name)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [line.rstrip("\n").split("\t") for line in f if line.strip() and not line.startswith("#")]


def load_sentences(code, examples):
    pairs, all_sents = load_tatoeba(code)
    linked = {p["id"]: p for p in pairs}
    out = []
    for i, (text, user) in all_sents.items():
        p = linked.get(i)
        user = "unknown" if user == "\\N" else user
        credit = f"Tatoeba #{i} ({user})" + (f" / #{p['en_id']} ({p['en_user']})" if p else "")
        out.append({"id": i, "src": "tatoeba", "text": nfc(text), "en": p["en"] if p else "", "credit": credit})
    count = collections.Counter()
    for w, text, en in examples:
        count[w] += 1
        out.append({"id": f"k{w}{count[w]}", "src": "wikt", "text": text, "en": en, "credit": f"Wiktionary: {w}"})
    with open(os.path.join(DATA, "tamil", "sentences.tsv"), encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            out.append({"id": r["id"], "src": r["source"], "text": nfc(r["text"]), "en": r["english"] or "", "credit": r["credit"]})
    english = {r[0]: r[1] for r in tsv("tam_english.tsv")}      # written by Cloze Enough: closer to the Tamil than the source's own
    seen, uniq = set(), []
    for p in out:
        if p["text"] in seen:
            continue
        seen.add(p["text"])
        p["own"] = p["id"] in english
        p["en"] = english.get(p["id"], p["en"])
        p["spans"] = [(m.group(), m.span()) for m in TAMIL.finditer(p["text"])]
        uniq.append(p)
    return uniq


def build():
    code, cfg = "tam", CFG
    entries, forms, parts, infs, helper, past, examples = load_dictionary()
    fixed = {nfc(r[0]): nfc(r[1]) for r in tsv("tam_forms.tsv")}
    written = {nfc(k): v for k, v in load_overrides(code).items()}
    for w, (mean, pos, rd) in written.items():       # words with a hand-written meaning that the dictionary lacks
        if mean != "-" and w not in entries:
            entries[w] = [{"word": w, "_glosses": [mean], "pos": pos}]
            forms[iso(w)].add(w)
            for x in noun_forms(iso(w)) if pos == "noun" else ():
                forms[x].add(w)
    simple = collections.defaultdict(set)            # compound verbs without a table: கவலைப்படு is conjugated like படு
    for x, ws in forms.items():
        for w in ws:
            simple[w].add(x)
    for w, ents in entries.items():
        i = iso(w)
        if any(e.get("pos") == "verb" for e in ents) and len(simple[w]) < 30:
            base = next((b for b in COMPOUND if i.endswith(iso(b)) and w != b), None)
            for x in simple[base] if base else ():
                if x[0] == iso(base)[0]:
                    y = i[:-len(iso(base))] + x
                    forms[y].add(w)
                    for table in (parts, infs):
                        if base in table.get(x, ()):
                            table[y].add(w)
    analyse = make_analyser(entries, forms, parts, infs, helper)
    sents = load_sentences(code, examples)

    counts = {s: collections.Counter() for s in WEIGHTS}
    for p in sents:
        counts[GROUP.get(p["src"], p["src"])].update(t for t, _ in p["spans"])
    with open(os.path.join(DATA, "tamil", "subtitles.txt"), encoding="utf-8") as f:
        for line in f:
            t, n = line.split()
            if TAMIL.fullmatch(nfc(t)):
                counts["subs"][nfc(t)] += int(n)
    raw = collections.Counter()                      # occurrences per million words, weighted by source
    for s, c in counts.items():
        n = sum(c.values())
        for t, k in c.items():
            raw[t] += WEIGHTS[s] * k / n * 1e6

    # tokens with several readings: decide by how their sentences are translated
    usable = [p for p in sents if p["en"]]
    stats = EnglishStats([p for p in usable if p["src"] != "massive"])
    tok_pairs = collections.defaultdict(list)
    for p in usable:
        for t in {t for t, _ in p["spans"]}:
            if len(tok_pairs[t]) < 300:
                tok_pairs[t].append(p)
    chosen, ambiguous, size = {}, [], collections.Counter()
    for t in raw:
        c = () if t in fixed or len(t) < 2 and t not in entries else analyse(iso(t))
        if len(c) == 1:
            size[c[0]] += raw[t]
        chosen[t] = c
    for t, c in list(chosen.items()):
        if t in fixed:
            chosen[t] = fixed[t]
        elif not c:
            del chosen[t]
        else:
            prof = english_profile(tok_pairs[t], stats) if len(c) > 1 else {}
            score = {k: max((gloss_score(g, prof) for e in entries[k] for g in e["_glosses"]), default=0)
                     + 0.12 * (k == t) + 0.08 * (size[k] / (1 + max(size[x] for x in c))) for k in sorted(c)}
            chosen[t] = max(score, key=score.get)
            if len(c) > 1:
                ambiguous.append((raw[t], t, chosen[t], score))
    for t, k in list(chosen.items()):                # whole entries merged or dropped by hand
        k = fixed.get(k, k)
        if k == "-" or k not in entries:
            del chosen[t]
        else:
            chosen[t] = k

    # names written in Tamil letters that look like words: தோமும் 'Tom and' is not தோம் 'fault'. In a sentence whose
    # translation has a capitalised word that sounds like the Tamil word, the Tamil word is that name.
    def meaning_text(k):
        return " ".join(g for e in entries[k] for g in e["_glosses"]) + " " + str(written.get(k, ("",))[0])

    lower, upper = collections.Counter(), collections.Counter()
    for p in usable:
        lower.update(re.findall(r"\b[a-z]+", p["en"]))
        upper.update(w.lower() for w in re.findall(r"\b[A-Z][a-z]+", p["en"]))
    is_name = {w for w, n in upper.items() if lower[w] < 0.15 * n}      # 'Many' and 'When' start sentences; 'Tom' is a name
    as_name, seen, name_for = collections.Counter(), collections.Counter(), collections.defaultdict(collections.Counter)
    for p in sents:
        names = [(w, sound(w)) for w in set(re.findall(r"\b[A-Z][a-z]+", p["en"])) if w.lower() in is_name]
        p["names"] = set()
        for i, (t, _) in enumerate(p["spans"]):
            k = chosen.get(t)
            if not k:
                continue
            seen[k] += 1
            for w, sw in names:
                if len(sw) >= 2 and sounds_like(sw, sound_ta(t)) and not re.search(rf"\b{w}\b", meaning_text(k), re.I):
                    p["names"].add(i)
                    as_name[k] += 1
                    name_for[k][w] += 1
                    break

    cnt, surfaces, spread = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(set)
    for t, k in chosen.items():
        cnt[k] += raw[t]
        surfaces[k][t] += raw[t]
        spread[k] |= {s for s in counts if counts[s][t]}
    for k in cnt:                                    # a word found in one kind of text only is usually a topic word
        cnt[k] *= {1: 0.4, 2: 0.8}.get(len(spread[k]), 1)
    for k in as_name:                                # the share of its uses that are the name is not the word
        cnt[k] *= max(0.0, 1 - as_name[k] / seen[k])
    by_key = collections.defaultdict(list)
    for p in sents:
        p["keys"] = [chosen.get(t, t) for t, _ in p["spans"]]
        for i, ((_, span), k) in enumerate(zip(p["spans"], p["keys"])):
            if i not in p["names"]:
                by_key[k].append((p, span))

    out, rank_of = [], {}
    for k, c in sorted(cnt.items(), key=lambda x: (-x[1], x[0])):
        if not word_ok(code, k) or written.get(k, ("",))[0] == "-":
            continue                                 # meaning '-' in the overrides: not a word to teach
        ents = entries[k]
        prof = english_profile([p for p, _ in by_key[k] if p["en"]], stats)
        mean, idx = best_meaning([e["_glosses"] for e in ents], prof)
        if not mean:
            if k not in written:
                continue
            idx = 0
        main = ents[idx]
        rank_of[k] = len(out) + 1
        out.append({"word": k, "reading": roman(k, starts_voiced([main])), "pos": POS_NAMES.get(main.get("pos"), main.get("pos", "")),
                    "meaning": mean, "rank": len(out) + 1, "key": k, "count": c})
        if len(out) >= int(cfg["size"] * POOL):
            break
    apply_overrides(code, out)

    # example sentences
    s_audio, w_audio = load_tatoeba_audio(code), load_commons_audio(code)
    cards, blocked, used = {}, blocked_ids(code), set()
    preset = {nfc(r[0]): r[1] for r in tsv("tam_sentences.tsv")}      # word -> sentence id, chosen in review
    reserved = set(preset.values())

    def pick(e):
        mw, best = meaning_words(e["meaning"]), None
        want = preset.get(e["key"])
        for p, span in by_key.get(e["key"], []):
            n = len(p["spans"])
            if want and p["id"] != want or not want and (p["id"] in reserved or not 2 <= n <= 13) or p["id"] in blocked:
                continue
            if p["id"] not in cards:
                cards[p["id"]] = presentable(p)
            q = cards[p["id"]]
            if not q or q["text"] in used:
                continue
            miss = not (mw & set(re.findall(r"[a-z]+", q["en"].lower()))) if mw else False
            hard = sum(1 for x in p["keys"] if rank_of.get(x, 10**6) > max(2400, e["rank"]))
            score = (4 * miss + 1.5 * hard + SOURCE_COST[p["src"]] - 2 * (p["id"] in s_audio) - 2 * p["own"]
                     + 0.6 * abs(n - 5), len(q["text"]), p["id"])
            if (best is None or score < best[0]) and sentence_ok(code, q):
                best = (score, q, span)
        return best

    for e in out:
        best = pick(e)
        if best:
            _, p, (a, b) = best
            t = p["text"]
            used.add(t)
            e["sentence"] = esc(t[:a]) + "<b>" + esc(t[a:b]) + "</b>" + esc(t[b:])
            e["cloze"] = esc(t[:a]) + '<span class="blank">' + "_" * max(3, b - a) + "</span>" + esc(t[b:])
            e["sentence_en"], e["credit"], e["sid"], e["hit"] = p["en"], p["credit"], p["id"], t[a:b]
            if p["own"]:
                e["credit"] += "; English by Cloze Enough"
            if p["id"] in s_audio:
                e["sent_audio"] = s_audio[p["id"]]
        wa = w_audio.get(e["word"])
        if wa:
            e["word_audio"] = wa[0]
        e["tags"] = ([e["pos"].replace(" ", "_")] if e["pos"] else []) + [t for t in e.get("tags", []) if t == "meaning_edited"]
        if e["pos"] == "verb" and past.get(e["key"]):       # the past stem can't be guessed from the root
            e["pos"] = f"verb, 'I' past: {past[e['key']]}"
    out = finalize(out, cfg["size"])

    # for reviewing the word list, and so that recordings of the deck's words are downloaded first
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    with open(f"{d}/word_forms.tsv", "w", encoding="utf-8") as f:
        f.write("rank\tword\tper million\tsentence\ttokens counted\n")
        for e in out:
            f.write(f"{e['rank']}\t{e['word']}\t{e['count']:.0f}\t{e.get('sid', '')}\t" +
                    " ".join(f"{t}:{n:.0f}" for t, n in surfaces[e["key"]].most_common(6)) + "\n")
    with open(f"{d}/not_in_deck.tsv", "w", encoding="utf-8") as f:
        f.write("kind\ttoken\tper million\tnote\n")
        for t, c in raw.most_common(12000):
            if t not in chosen and fixed.get(t) != "-":
                f.write(f"unknown\t{t}\t{c:.0f}\t{sum(1 for s in counts if counts[s][t])} sources\n")
        for c, t, best, score in sorted(ambiguous, reverse=True)[:1500]:
            f.write(f"ambiguous\t{t}\t{c:.0f}\t{best} <- " + " ".join(f"{k}:{v:.2f}" for k, v in score.items()) + "\n")
    with open(f"{d}/names.txt", "w", encoding="utf-8") as f:
        f.writelines(f"{k}\t{as_name[k]} of {seen[k]}\t" + " ".join(f"{w}:{n}" for w, n in name_for[k].most_common(5)) + "\n"
                     for k in sorted(as_name, key=lambda k: -as_name[k]))
    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)
    with open(os.path.join(DATA, "wanted", "tam.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(e["word"] for e in out) + "\n")

    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Meanings, parts of speech, word forms, some example sentences and translations"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("Pratham Books stories, from the Global ASP source texts", "https://github.com/global-asp/pb-source", "CC BY 4.0",
         "Word frequencies, example sentences and translations"),
        ("Modern Written Tamil Treebank (P. Krishnamurthy, K. Sarveswaran), sentences from T. Lehmann, A Grammar of Modern Tamil",
         "https://github.com/UniversalDependencies/UD_Tamil-MWTT", "CC BY-SA 4.0", "Word frequencies and example sentences"),
        ("Tamil and English Wikipedia, collected by OPUS (J. Tiedemann, 2012)", "https://opus.nlpl.eu", "CC BY-SA 4.0",
         "Word frequencies, example sentences and translations"),
        ("MASSIVE 1.1, Amazon.com Inc., built on SLURP", "https://github.com/alexa/massive", "CC BY 4.0",
         "Word frequencies, example sentences and translations; punctuation added"),
        ("FrequencyWords by Hermit Dave, from OpenSubtitles", "https://github.com/hermitdave/FrequencyWords", "CC BY-SA 4.0",
         "Word frequencies"),
    ]
    people = set()
    for e in out:
        if e.get("sent_audio"):
            people.add((e["sent_audio"]["user"], e["sent_audio"]["licence"], "sentence recordings on Tatoeba"))
        if e.get("word_audio"):
            a = e["word_audio"]
            people.add((a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}"))
    return cfg, out, sources, sorted(people)


# ------------------------------------------------------------------ sentences
GRIM = re.compile(r"\b(rap(e|ed|es|ist)|murder\w*|kill\w*|suicid\w*|behead\w*|genocid\w*|tortur\w*|terroris\w*|massacre\w*|"
                  r"sex\w*|porn\w*|corpses?|dead bod\w+|slaughter\w*|executed)\b", re.I)
EN_QUESTION = re.compile(r"^(what|who|where|when|why|how|which|is|are|do|does|did|can|could|will|would|have|has|should|am)\b", re.I)


def presentable(p):
    """The pair as printed on a card, or None if it can't be one. The Tamil text keeps its length up to its end, so spans stay valid."""
    t, en = p["text"].rstrip(), " ".join(p["en"].split())
    if not en or re.search(r"[A-Za-z]", t):
        return None
    if p["src"] == "massive" and not p["own"]:
        q = bool(EN_QUESTION.match(en))
        en = re.sub(r"\bi\b", "I", en)
        return dict(p, text=t + ("?" if q else "."), en=en[:1].upper() + en[1:] + ("?" if q else "."))
    t = re.sub(r"\s+([.?!])$", r"\1", t)
    if not re.search(r"[.?!][\"']?$", t):
        t += en[-1] if en[-1] in ".?!" else ""
    if not p["own"] and p["src"] in ("pb", "wiki"):
        if t.count('"') % 2 or en.count('"') % 2 or ("?" in t) != ("?" in en) or GRIM.search(en):
            return None
        if p["src"] == "pb" and not 0.8 <= len(en.split()) / len(p["spans"]) <= 2.6:
            return None
    return dict(p, text=t, en=en)
