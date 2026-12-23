"""Egyptian Arabic (Cairo): words ranked over Tatoeba, SMOL and OLDI Seed, hand-written meanings checked against
English Wiktionary (via kaikki.org) and GATITOS, example sentences from the same collections.

Three things need care. Spelling is not fixed (ده / دا, النهارده / النهاردة, أنا / انا), so words are compared by a key
(see fold). One written word can hold several: وبيقولهاله 'and he says it to him', so tokens are taken apart into a
dictionary word plus what is attached (see Forms). And much of what is published as Egyptian slips into Standard Arabic:
sentences with Standard-only words or endings are neither counted nor shown (see STANDARD)."""
import collections, csv, functools, gzip, json, os, re
import brand
from arabic import VOWEL_MARKS, WORD_RE, clean, fold, roman
from common import EN_BASE, OUT, DATA, POOL, EnglishStats, blocked_ids, english_profile, esc, \
    finalize, gloss_score, load_commons_audio, load_tatoeba, load_tatoeba_audio, meaning_words, \
    sentence_ok, word_ok
from lang_wikt import SKIP_POS, SKIP_TAGS

CFG = {"code": "arz", "name": "Egyptian Arabic", "title": brand.deck_title("Egyptian Arabic", "Core 2000"),
       "file": brand.file_name("Egyptian Arabic", "Core 2000"), "template": "Right-to-left", "bcp47": "arz", "size": 2000,
       "sentence_note": "each card names the source of its sentence: a Tatoeba number and contributor, a SMOL or OLDI Seed "
                        "number, or a Wiktionary entry. Egyptian Arabic has no fixed spelling, so sentences keep the "
                        "spelling of their source."}
# How much each collection counts towards a word's frequency, whatever its size: SMOL is dialogues and short texts,
# OLDI Seed is encyclopedia sentences.
WEIGHTS = {"tatoeba": 0.40, "smol": 0.45, "oldi": 0.15}
SOURCE_COST = {"tatoeba": 0, "wikt": 0, "smol": 1.5, "oldi": 5}

# ------------------------------------------------------------------ spelling
# written as two or three words but learnt as one
PHRASES = ["على طول", "من فضلك", "يا ريت", "يا ترى", "من غير", "الحمد لله", "إن شاء الله", "ان شاء الله", "صباح الخير", "مساء الخير",
           "مع السلامة", "مع السلامه", "على الأقل", "على الاقل", "زي ما", "لو سمحتي", "لو سمحتوا", "لو سمحت",
           "تصبح على خير", "تصبحي على خير", "تصبحوا على خير", "قد إيه", "قد ايه", "أد إيه", "اد ايه"]
TOKEN_RE = re.compile(f"(?<![\u0621-\u0652])(?:{'|'.join(PHRASES)})(?![\u0621-\u0652])|{WORD_RE.pattern}")


STANDARD = re.compile(
    r"(?<!\S)[\"(]?[وف]?(?:لقد|قد(?! [إا]يه)|سوف|[ا-ي]?الذي|التي|للتي|الذين|اللذان|اللذين|هذا|هذه|هذان|هؤلاء|ذلك|تلك|لم|لن|ليس|ليست|ليسوا|لست|لسنا|"
    r"ماذا|لماذا|نحن|كيف|أين|متى|الآن|يجب|حيث|إنهما|أيضًا|أيضا|أيضاً|حول|عندما|لكي|كي|لذلك|لذا|يوجد|توجد|أريد|تريد|يريد|نريد|"
    r"ينبغي|بينما|أثناء|كلا|كلتا|سيكون|ستكون|يمكن أن|يمكن إن|من المرجح أن|يمكنك|يمكنني|يمكننا|يمكنه|يمكنها|تمكن|يستطيع|تستطيع|أستطيع|سواء|إذ|لدي|لديه|لديها|لديك|لدينا|"
    r"لديهم|جدًا|نعم|كما|سيتم|يتم|تتم|هنالك|إلي|حينما|مثل|كثير|كثيرة|كثيرا|كثيرًا|بكثير|بالطبع|للغاية|منذ|ثم|بل|امرأة|كانت هناك|كان هناك|من الصعب|ما معنى|والجدير بالذكر|بالخارج|أخذت|لا [تي]\S{3,}|هناك العديد|العديد من|أحد الأيام|أن [ني]جد|يمكنهم|تشاهد|يدخل إلى|حفيدتها|أكثر|دائمًا|دائما|عليك أن|عليه أن|أمي وأبي|إنني|إنك|لأنني|أنني|"
    r"س[ينتأ][\u0621-\u064a]{3,}|[يت][\u0621-\u064a]{2,}ون|[يت][\u0621-\u064a]{2,}ان)(?=[\s،؛.؟?!:,\")]|$)")
OK_STANDARD_LOOK = {"تعاون", "تليفون", "تلفزيون", "ستات", "سنين", "سنتين", "ستين", "سناني", "سناره", "تهاون", "يونان", "تلفون", "تمان", "تعبان", "سيناء", "سينما", "سينمات", "سيناريو", "ستاير", "ستاره", "سناب", "سياده", "سياره", "تيران", "يابان", "ستايل", "ستوديو", "سندوتش", "سنوي", "سنويا", "سنتي", "سيده", "سيدات", "سيدي", "سياسه", "سياسي", "سياسيه", "سياق", "سياحه", "سياحي"}
ADVERBS = {"شكرا", "فعلا", "طبعا", "مثلا", "دايما", "ابدا", "اصلا", "اهلا", "سهلا", "حالا", "فورا", "تقريبا", "غالبا", "احيانا", "اخيرا", "جدا", "عموما",
           "خصوصا", "تماما", "قطعا", "اولا", "ثانيا", "ثالثا", "مرحبا", "عفوا", "كتيرا", "مباشره", "عاده", "خاصه", "مبدييا", "اكيدا", "سوا", "ليلا", "معا"}
EGYPTIAN = re.compile(
    r"(?<!\S)[\"(]?(?:[وف]?(?:ده|دي|دا|دول|اللي|مش|عشان|علشان|عاي[زز]\S*|عاوز\S*|دلوقتي|النهارد[هة]|[اإ]يه|ليه|فين|[اإ]زاي|[اإ]متى|مين|كد[هاة]|لس[هة]|بس|"
    r"[أا]وي|قوي|برض[هو]|برد[هو]|كمان|زي|[اإ]حنا|[اإ]نتي|[اإ]نتو|بتاع\S*|حاج[هة]|في[هة]|مفيش|مافيش|ماكانش|مكانش|كويس\S*|جو[هةا]|بر[هةا]|لحد|"
    r"شوي[هة]|هم[ها]|هنا|تاني\S*|أيو[هة]|يلا|كتير\S*|عند\S*|لازم|ممكن|بقى|علي[ا]|معايا)|"
    r"[وف]?ما?\S{3,}ش|[وف]?ب[ينتا]\S{2,}|[وف]?[هح][ينتا]\S{2,})(?=[\s،؛.؟?!:,\")]|$)")


def standard(text):
    """Does the sentence use words or endings that only Standard Arabic has?"""
    if re.match(r'"?إنه[ام]?\s', text):
        return True
    if any(fold(m.group().strip("\"( ")) not in OK_STANDARD_LOOK for m in STANDARD.finditer(text)):
        return True
    ends = (fold(w) for w in re.findall(r"[\u0621-\u0652]+(?:ًا|اً)(?![\u0621-\u064a])", text))     # a case ending: كتابًا
    return any(w not in ADVERBS and w[1:] not in ADVERBS and not w.endswith("يا") for w in ends)


# ------------------------------------------------------------------ dictionary
def load_dictionary():
    """entries: {key: [entry]}; listed: {inflected form: {(key, kind)}} with kind 'verb' or 'noun'"""
    entries, listed = collections.defaultdict(list), collections.defaultdict(set)
    alias = {}
    with gzip.open(os.path.join(DATA, "wiktionary", "arz.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            w = fold(e.get("word", ""))
            if not w or " " in w or not WORD_RE.fullmatch(e["word"]) or e.get("pos") in SKIP_POS:
                continue
            good = []
            for s in e.get("senses", []):
                target = (s.get("form_of") or s.get("alt_of") or [{}])[0].get("word")
                glosses = [g for g in s.get("glosses", []) if g]
                if target:
                    if fold(target) != w:
                        alias.setdefault(w, fold(target))
                elif glosses and not set(s.get("tags", [])) & (SKIP_TAGS - {"slang"}):
                    good.append(glosses[-1])
            if not good:
                continue
            forms = [(fold(x.get("form", "")), set(x.get("tags", [])), x.get("roman", "")) for x in e.get("forms", [])]
            rd = next((x["form"] for x in e.get("forms", []) if "romanization" in x.get("tags", [])), "")
            present = next((r for _, t, r in forms if "non-past" in t and r and (len(t) == 1 or {"third-person", "masculine", "singular"} <= t)), "")
            kind = "verb" if e["pos"] == "verb" else "noun"
            entries[key(w, kind)].append(dict(e, _glosses=good, _reading=roman(rd), _present=roman(present)))
            for t, tags, _ in forms:
                if WORD_RE.fullmatch(t or "") and not tags & {"romanization", "table-tags", "inflection-template", "participle", "noun-from-verb"}:
                    listed[t].add((key(w, kind), kind))
    return entries, listed, alias


# ------------------------------------------------------------------ word forms
OBJECT = ["", "ني", "ك", "كي", "ه", "ها", "نا", "كم", "كو", "هم"]
TO = ["", "لي", "لك", "لكي", "له", "لها", "لنا", "لكم", "لكو", "لهم", "هالي", "هولي", "هالك", "هولك", "هاله", "هوله", "هالها", "هالهم", "هولهم"]
ATTACHED = sorted({o + t for o in OBJECT for t in ("", "لي", "لك", "له", "لها", "لنا", "لكم", "لهم")} | set(TO), key=lambda x: (len(x), x))
MINE = ["", "ي", "يا", "ك", "كي", "ه", "ها", "نا", "كم", "كو", "هم"]


def verb_forms(past, present, doubled=False):
    """{form: {'past', 'present', 'imperative', 'first'}} for a verb given as fold(past) and fold(present), both 'he': كتب, يكتب."""
    out = collections.defaultdict(set)
    def add(kind, *forms):
        for f in forms:
            out[f].add(kind)
    first, stem = ("ت", "تي", "توا", "تو", "نا"), present[1:]
    if past[-1] in "يا" and len(past) > 2:                       # مشي, جري, اشتري
        b = past[:-1]
        add("past", past, b + "ا", b + "ي", b + "ت", b + "يت", b + "وا", b + "و", b + "يوا", b + "يو", *(b + "ي" + x for x in first))
    elif len(past) > 2 and past[-2] == "ا" and not doubled:      # راح, جاب, اختار
        b = past[:-2] + past[-1]
        add("past", past, past + "ت", past + "وا", past + "و", *(b + x for x in first), *(past + x for x in first))
    elif doubled:                                                # حب, حط
        add("past", past, past + "ت", past + "وا", past + "و", *(past + "ي" + x for x in first))
    else:
        add("past", past, past + "وا", past + "و", *(past + x for x in first))
    if stem[-1] in "يا":
        ends = [stem, stem[:-1] + "ا", stem[:-1] + "ي", stem[:-1] + "وا", stem[:-1] + "و"]
    else:
        ends = [stem, stem + "ي", stem + "وا", stem + "و"]
    add("present", *(p + x for p in "اينت" for x in ends))
    add("first", ends[0])                                        # with a prefix it is 'I': بكتب, هكتب; without, 'write!'
    add("imperative", *ends, *("ا" + x for x in ends))
    return out


class Forms:
    """Which dictionary words a token can be a form of."""

    def __init__(self, verbs, nouns, listed, fixed):
        """verbs: {key: [(past, present, doubled)]}; nouns: set of keys; fixed: {token: key} from arz_forms.tsv"""
        self.words = set(nouns)
        self.verb, self.noun = collections.defaultdict(set), collections.defaultdict(set)
        for k, vs in verbs.items():
            for past, present, doubled in set(vs):
                for f, kinds in verb_forms(past, present, doubled).items():
                    self.verb[f] |= {(k, kind) for kind in kinds}
        for f, ks in listed.items():
            for k, kind in ks:
                if kind == "noun" and k in self.words:
                    self.noun[f].add(k)
        for k in nouns:
            self.noun[k].add(k)
        for f, k in fixed.items():                               # its own prefixes and endings: خلايا -> للخلايا
            if k in nouns and len(f) > 2:
                self.noun[f].add(k)

    def nominal(self, s):
        """[(key, cost)] for a word without prefixes: itself, a listed plural, feminine, sound plural, with a possessor."""
        out = {k: (0 if k == s else 1) for k in self.noun.get(s, ())}
        for end in MINE:
            if end and not (s.endswith(end) and len(s) - len(end) >= 2):
                continue
            b = s[:-len(end)] if end else s
            tries = [(b, 1), (b[:-1] + "ه", 1)] if end and b.endswith("ت") else [(b, 1)]
            if len(b) > 3 and b.endswith(("ين", "ات")):
                tries += [(b[:-2], 2), (b[:-2] + "ه", 2)] + ([(b[:-2] + "ي", 2)] if b[-3] == "ي" else [])
            if len(b) > 3 and b.endswith("ه"):
                tries += [(b[:-1], 2)]
            if len(b) > 4 and b.endswith("يه"):
                tries += [(b[:-1], 1)]
            if len(b) > 4 and b.endswith("تين"):
                tries += [(b[:-3] + "ه", 2)]
            for t, c in tries:
                for k in self.noun.get(t, ()):
                    out[k] = min(out.get(k, 9), c + bool(end) + (k != t))
        return list(out.items())

    def verbal(self, s, negative):
        out = {}
        for asp in ("", "ب", "ه", "ح"):
            if asp and not s.startswith(asp):
                continue
            r = s[len(asp):]
            for a in ATTACHED:
                if a and not (r.endswith(a) and len(r) - len(a) >= 2):
                    continue
                b = r[:-len(a)] if a else r
                for t in ((b, b + "ا") if a and b.endswith("و") else (b, b[:-1] + "ي") if a and b.endswith("ا") else (b,)):
                    for k, kind in self.verb.get(t, ()):
                        if asp and kind not in ("present", "first"):
                            continue
                        out[k] = min(out.get(k, 9), 1 + bool(a) - 0.5 * bool(asp) + (len(a) > 2) + 0.5 * (not asp and kind in ("first", "imperative")) - 0.5 * negative)
        return list(out.items())

    @functools.lru_cache(None)
    def analyse(self, token):
        """[(key, cost)], cheapest first. A cost is roughly the number of things attached to the word."""
        best = {}
        def add(found, extra):
            for k, c in found:
                if c + extra < best.get(k, 99):
                    best[k] = c + extra
        for conj in ("", "و", "ف"):
            if conj and not (token.startswith(conj) and len(token) > 2):
                continue
            t, x = token[len(conj):], 0.6 * bool(conj)
            add(self.nominal(t), x)
            for pre in ("ال", "بال", "لل", "كال", "عال", "هال", "ب", "ل", "ع", "ك"):
                r = t[len(pre):]
                if t.startswith(pre) and len(r) > 1:
                    add([(k, c) for k, c in self.nominal(r) if "ل" not in pre[1:] or True], x + (0.5 if len(pre) > 1 else 1.2))
            add(self.verbal(t, False), x)
            if t.endswith("ش") and len(t) > 3:
                core = t[:-1]
                for m in ("ما", "م", ""):
                    if core.startswith(m) and len(core) - len(m) > 1:
                        add(self.verbal(core[len(m):], True), x + 0.3 + 0.5 * (not m))
                        for k, c in self.nominal(core[len(m):]):
                            if k in ("عند", "مع", "كان", "علي", "ل", "في", "فيه"):
                                add([(k, c)], x)
        return sorted(best.items(), key=lambda kc: (kc[1], kc[0]))


def rows_of(name):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", name)
    with open(path, encoding="utf-8") as f:
        return [line.rstrip("\n").split("\t") for line in f if line.strip() and not line.startswith("#")]


def key(word, pos):
    """Verbs have keys of their own, so أكل 'to eat' and أكل 'food' are two cards."""
    return ("v:" if pos == "verb" else "") + fold(word)


def load_words():
    """overrides/arz.tsv: {key: (word, meaning, part of speech, reading)}. Words with the same key (وصل 'to arrive',
    وصّل 'to deliver') get #2, #3; see twins in build()."""
    out, key_of = {}, {}
    for word, meaning, pos, reading in rows_of("arz.tsv"):
        k = first = key(word, pos)
        n = 1
        while k in out:
            n += 1
            k = f"{first}#{n}"
        out[k], key_of[word] = (word, meaning, pos, reading), k
    return out, key_of


def load_forms(key_of):
    """overrides/arz_forms.tsv: token, word it belongs to ('-' drops it)."""
    return {fold(t): "-" if w == "-" else key_of[w].split("#")[0] for t, w in rows_of("arz_forms.tsv")}


# ------------------------------------------------------------------ sentences
IRREGULAR = dict(x.split("=") for x in """ate=eat eaten=eat slept=sleep wrote=write written=write bought=buy brought=bring sold=sell drank=drink
ran=run sat=sit stood=stand spoke=speak spoken=speak broke=break broken=break drove=drive rode=ride fell=fall fallen=fall kept=keep met=meet paid=pay
sent=send spent=spend taught=teach wore=wear won=win lost=lose heard=hear held=hold caught=catch chose=choose began=begin begun=begin built=build
burnt=burn cut=cut drew=draw flew=fly forgot=forget forgotten=forget forgave=forgive grew=grow grown=grow hid=hide hidden=hide hit=hit hurt=hurt
led=lead lent=lend lit=light read=read rang=ring rose=rise sang=sing sank=sink stole=steal stolen=steal swam=swim threw=throw thrown=throw woke=wake
left=leave became=become died=die lying=lie men=man women=woman children=child feet=foot teeth=tooth lives=life wives=wife leaves=leaf me=I him=he
her=she us=we them=they these=this those=that better=good worse=bad dying=die understood=understand meant=mean felt=feel""".split())


def load_sentences():
    pairs, everything = load_tatoeba("arz")
    english = {p["id"]: p for p in pairs}
    out = []
    for sid, (text, user) in everything.items():
        p = english.get(sid)
        out.append({"id": sid, "src": "tatoeba", "text": clean(text), "en": p["en"] if p else "", "group": sid,
                    "credit": f"Tatoeba #{sid} ({user})" + (f" / #{p['en_id']} ({p['en_user']})" if p else "")})
    with open(os.path.join(DATA, "egyptian", "sentences.tsv"), encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            out.append({"id": r["id"], "src": r["source"], "text": clean(r["text"]), "en": r["english"], "credit": r["credit"],
                        "group": r["id"].split(".")[0]})
    with gzip.open(os.path.join(DATA, "wiktionary", "arz.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            for s in e.get("senses", []):
                for n, x in enumerate(s.get("examples", []), 1):
                    en = x.get("english") or x.get("translation") or ""
                    t = clean(x.get("text", ""))
                    if en and len(WORD_RE.findall(t)) > 1 and not re.search(r"[A-Za-z/→+]", t):
                        out.append({"id": f"wikt-{e['word']}-{fold(t)}", "src": "wikt", "text": t, "en": clean(re.sub(r"[\[\]]", "", en)),
                                    "group": e["word"], "credit": f"Wiktionary, entry {e['word']}"})
    return out


def english_words(p):
    """Words of the translation, with the base of irregular ones: 'ate' also counts as 'eat'."""
    w = set(re.findall(r"[a-z]+", p["en"].lower()))
    return w | {IRREGULAR.get(x) or EN_BASE.get(x, x) for x in w}


def presentable(p):
    """Can the pair be shown on a card? Whole short sentences with matching ends and lengths."""
    t, en = p["text"], p["en"]
    if not en or re.search(r"[A-Za-z@#*|_\[\]()/<>{}=]|\d{3}|\.\.|…", t) or re.search(r"[@#*|_\[\]()<>{}=]|\.\.|…", en):
        return False
    if t.count('"') % 2 or en.count('"') % 2 or t.endswith((":", "،", ",", ";", "؛")) or len(re.findall(r"[.!?؟](?=\s)", t)) > 1:
        return False
    if (t[-1:] in "؟?") != (en[-1:] == "?") and p["src"] != "tatoeba":
        return False
    if len(re.findall(r"[.!?؟]+(?=\s)", t)) > len(re.findall(r"[.!?]+(?=\s)", en)):
        return False
    a, b = len(WORD_RE.findall(t)), len(en.split())
    return p["src"] in ("tatoeba", "wikt") or 0.4 <= a / max(b, 1) <= 1.5


def build():
    code, cfg = "arz", CFG
    entries, listed, alias = load_dictionary()
    written, key_of = load_words()
    fixed = load_forms(key_of)
    glossary = collections.defaultdict(list)
    with open(os.path.join(DATA, "egyptian", "gatitos.tsv"), encoding="utf-8") as f:
        for en, ar in (line.rstrip("\n").split("\t") for line in f):
            if WORD_RE.fullmatch(ar):
                glossary[fold(ar)].append((en, ar))

    entries = {k: v for k, v in entries.items() if k in written}
    # hand-written words, on top of the dictionary's
    twins = collections.defaultdict(list)
    for k, (word, meaning, pos, reading) in written.items():
        old = entries.get(k, [])
        if "#" in k:
            twins[k.split("#")[0]].append(k)
        past, _, present = reading.partition(" / ") if pos == "verb" else (reading, "", "")
        same = old[0] if old else {}
        entries[k] = [{"word": word, "pos": "verb" if pos == "verb" else pos, "_glosses": [meaning], "_reading": past, "_present": present,
                       "forms": same.get("forms", [])}]
    verbs, nouns = collections.defaultdict(list), set()
    for k, ents in entries.items():
        for e in ents:
            if e.get("pos") != "verb":
                nouns.add(k)
                continue
            past = k[2:].split("#")[0]
            r, present = e["_reading"], e["_present"]
            doubled = bool(re.search(r"([^aeiouāēīōū])\1$", r)) and len(past) < 5
            stem = past[1:] if past[0] == "ا" and len(past) > 2 and not present.startswith("yā") and not re.match("y[aiu]'", present) else past
            last = re.sub(r"[^āēīōūaiu]", "", present)[-1:]
            if len(stem) > 2 and stem[-2] == "ا" and not doubled and last in ("ā", "ī", "ū"):
                stem = stem[:-2] + {"ā": "ا", "ī": "ي", "ū": "و"}[last] + stem[-1]
            elif len(stem) == 2 and past[-2] == "ا" and past[0] != "ا" and last in ("ī", "ū"):
                stem = stem[0] + {"ī": "ي", "ū": "و"}[last] + stem[-1]
            verbs[k.split("#")[0]].append((past, "ي" + stem, doubled))
    for t, k in fixed.items():                       # a second present: يلاقي of لقى
        if k in verbs and t[0] == "ي" and t[-1] not in "اوه":
            verbs[k].append((k[2:], t, False))
    forms = Forms(verbs, nouns, listed, fixed)

    # sentences and what each token can be
    sents = load_sentences()
    for p in sents:
        p["spans"] = [(fold(m.group()), m.span()) for m in TOKEN_RE.finditer(p["text"])]
        p["standard"] = standard(p["text"])
    counts = {s: collections.Counter() for s in WEIGHTS}
    for p in sents:
        if p["src"] in counts and not p["standard"]:
            counts[p["src"]].update(t for t, _ in p["spans"])
    raw = collections.Counter()
    for s, c in counts.items():
        n = sum(c.values())
        for t, k in c.items():
            raw[t] += WEIGHTS[s] * k / n * 1e6

    usable = [p for p in sents if p["en"] and not p["standard"]]
    stats = EnglishStats(usable)
    tok_pairs = collections.defaultdict(list)
    for p in usable:
        for t in {t for t, _ in p["spans"]}:
            if len(tok_pairs[t]) < 300:
                tok_pairs[t].append(p)
    chosen, rivals, ambiguous = {}, {}, []
    for t in raw.keys() | tok_pairs.keys():
        if t in fixed:
            if fixed[t] != "-":
                chosen[t] = fixed[t]
            continue
        found = forms.analyse(t)
        if not found and t in alias:
            found = [(alias[t], 1)]
        if not found:
            continue
        low = found[0][1]
        near = [(k, c) for k, c in found if c <= low + 1.3][:8]
        if len(near) > 1:
            prof = english_profile(tok_pairs[t], stats)
            score = {k: max((gloss_score(g, prof) for e in entries[k] for g in e["_glosses"]), default=0) - 0.12 * (c - low) for k, c in near}
            near.sort(key=lambda kc: -score[kc[0]])
            ambiguous.append((raw[t], t, near[0][0], score))
        chosen[t] = near[0][0]
        rivals[t] = [k for k, c in near[1:] if c <= low + 1.1]
    for t, k in list(chosen.items()):
        k = fixed.get(k, k)
        k = k if k in entries else alias.get(k, k)
        if k == "-" or k not in entries:
            del chosen[t]
        else:
            chosen[t] = k

    # which word it is in each sentence: the token's usual one, unless only another one's meaning is in the translation
    # (وصل: 'arrived' or 'delivered')
    sense = {k: meaning_words(w[1]) for k, w in written.items()}
    cnt, surfaces, spread = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(set)
    by_key = collections.defaultdict(list)
    seen = collections.Counter(t for p in usable for t, _ in p["spans"])
    for p in usable:
        p["keys"], en = [], None
        for t, span in p["spans"]:
            k = chosen.get(t)
            if not k:
                p["keys"].append("-" if fixed.get(t) == "-" else t)
                continue
            others = twins.get(k, []) + [x for o in rivals.get(t, []) for x in [o] + twins.get(o, [])]
            if others:
                en = en or english_words(p)
                if not sense.get(k, set()) & en:
                    k = next((o for o in others if sense.get(o, set()) & en), k)
            p["keys"].append(k)
            cnt[k] += raw[t] / seen[t]
            surfaces[k][t] += raw[t] / seen[t]
            by_key[k].append((p, span, t))
            spread[k].add(p["group"])
    for t, k in chosen.items():
        if t not in seen:                            # only in sentences without a translation
            cnt[k] += raw[t]
            surfaces[k][t] += raw[t]
    for k in cnt:                                    # a word found in one or two texts only is usually a topic word
        cnt[k] *= {0: 0.3, 1: 0.3, 2: 0.6}.get(len(spread[k]), 1)

    out, rank_of = [], {}
    for k, c in cnt.most_common():
        if k not in written or not word_ok(code, fold(written[k][0])):
            continue
        word, meaning, pos, reading = written[k]
        rank_of[k] = len(out) + 1
        out.append({"word": word, "reading": reading, "pos": pos, "meaning": meaning, "rank": len(out) + 1, "key": k, "count": c, "tags": []})
        if len(out) >= int(cfg["size"] * POOL):
            break

    # example sentences
    s_audio, w_audio = load_tatoeba_audio(code), load_commons_audio(code)
    # a recording named with vowel marks (نَفَس 'breath') is only for the word written that way, not for نفس 'same'
    w_audio = {w if VOWEL_MARKS.search(w) else fold(w): a for w, a in w_audio.items()}
    blocked, used, shown = blocked_ids(code), collections.Counter(), {}

    def pick(e, again):
        mw, best = meaning_words(e["meaning"]), None
        for p, span, t in by_key.get(e["key"], []):
            n = len(p["spans"])
            if not 2 <= n <= 14 or p["id"] in blocked or used[p["text"]] > again:
                continue
            if p["id"] not in shown:
                shown[p["id"]] = presentable(p) and sentence_ok(code, p)
            if not shown[p["id"]]:
                continue
            miss = bool(mw) and not mw & english_words(p)
            hard = sum(1 for x in p["keys"] if x != "-" and rank_of.get(x, 10**6) > max(2200, e["rank"]))
            plain = not EGYPTIAN.search(p["text"]) and n > 3
            score = (6 * miss + 1.5 * hard + SOURCE_COST[p["src"]] + 3 * plain + 3 * (n < 3) + 1.5 * (p["text"][-1:] not in ".!?؟") - 2 * (p["id"] in s_audio) + 0.5 * abs(n - 6)
                     + 2 * used[p["text"]] + 0.5 * (t != fold(e["word"])), len(p["text"]), p["id"])
            if best is None or score < best[0]:
                best = (score, p, span)
        return best

    # rare words choose first: common words have plenty of other sentences
    for e in sorted(out, key=lambda e: len(by_key.get(e["key"], []))):
        best = pick(e, 0) or pick(e, 1)
        if best:
            _, p, (a, b) = best
            t = p["text"]
            used[t] += 1
            e["sentence"] = esc(t[:a]) + "<b>" + esc(t[a:b]) + "</b>" + esc(t[b:])
            e["cloze"] = esc(t[:a]) + '<span class="blank">' + "_" * max(3, b - a) + "</span>" + esc(t[b:])
            e["sentence_en"], e["credit"], e["sid"], e["src"] = p["en"], p["credit"], p["id"], p["src"]
            if p["id"] in s_audio:
                e["sent_audio"] = s_audio[p["id"]]
        recorded = w_audio.get(e["word"]) or ("#" not in e["key"] and w_audio.get(fold(e["word"])))
        if recorded:
            e["word_audio"] = recorded[0]
        e["tags"] = ([e["pos"].replace(" ", "_")] if e["pos"] else []) + e["tags"]
    out = finalize(out, cfg["size"])

    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)       # the audio step looks for recordings of these
    with open(os.path.join(DATA, "wanted", "arz.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(e["word"] for e in out if " " not in e["word"]) + "\n")

    # for reviewing the word list
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    with open(f"{d}/word_forms.tsv", "w", encoding="utf-8") as f:
        f.write("rank\tword\tper million\tsentence\ttokens counted\n")
        for e in out:
            f.write(f"{e['rank']}\t{e['word']}\t{e['count']:.0f}\t{e.get('sid', '')}\t" +
                    " ".join(f"{t}:{n:.0f}" for t, n in surfaces[e["key"]].most_common(8)) + "\n")
    with open(f"{d}/not_in_deck.tsv", "w", encoding="utf-8") as f:
        f.write("kind\ttoken\tper million\tnote\n")
        for t, c in raw.most_common():
            if (t not in chosen or chosen[t] not in written) and fixed.get(t) != "-" and c > 5:
                f.write(f"unknown\t{t}\t{c:.0f}\t" + ", ".join(en for en, _ in glossary.get(t, [])) + "\n")
        for c, t, best, score in sorted(ambiguous, reverse=True)[:1500]:
            f.write(f"ambiguous\t{t}\t{c:.0f}\t{best} <- " + " ".join(f"{k}:{v:.2f}" for k, v in score.items()) + "\n")
    known = sum(raw[t] for t in chosen) / max(1, sum(raw.values()))
    print(f"arz: {len(out)} words, {sum(1 for e in out if e.get('cloze'))} with a sentence; {known:.0%} of running words matched; "
          f"{sum(p['standard'] for p in sents)} of {len(sents)} sentences left out as Standard Arabic")

    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Help with word forms and meanings, and some example sentences"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("SMOL and GATITOS, Google (I. Caswell et al., 2025; A. Jones et al., 2023)", "https://huggingface.co/datasets/google/smol",
         "CC BY 4.0", "Word frequencies, example sentences and translations (SMOL), help with word meanings (GATITOS)"),
        ("OLDI Seed, first released as NLLB Seed (NLLB Team and Open Language Data Initiative), from English Wikipedia",
         "https://huggingface.co/datasets/openlanguagedata/oldi_seed", "CC BY-SA 4.0",
         "Word frequencies, example sentences and translations"),
    ]
    people = set()
    for e in out:
        if e.get("sent_audio"):
            people.add((e["sent_audio"]["user"], e["sent_audio"]["licence"], "sentence recordings on Tatoeba"))
        if e.get("word_audio"):
            a = e["word_audio"]
            people.add((a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}"))
    return cfg, out, sources, sorted(people)
