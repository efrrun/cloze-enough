"""Modern Standard Arabic: words ranked over Tatoeba and Global Voices, meanings, vowelled spellings and full inflection
tables from English Wiktionary (via kaikki.org), example sentences from the same two collections.

Arabic is written without short vowels and with small words attached (وبكتابهم 'and with their book'), so one written
token can belong to several dictionary words. Each token is taken apart into every (dictionary word, cost) it could be,
and the choice is made sentence by sentence: how common each word is, whether its meaning is in the English translation,
and any vowel marks the writer did put in.

The hand-checked word files (overrides/ara.tsv and overrides/ara_forms.tsv) cover most of the deck and this repo is public, so
they are not committed."""
import collections, csv, functools, gzip, json, math, os, re, unicodedata
import brand
from arabic import VOWEL_MARKS, WORD_RE, clean, fold, roman
from common import EN_BASE, OUT, DATA, POOL, EnglishStats, best_meaning, blocked_ids, english_profile, esc, finalize, \
    load_commons_audio, load_tatoeba, load_tatoeba_audio, meaning_words, sentence_ok, word_ok
from lang_wikt import POS_NAMES, SKIP_POS, SKIP_TAGS

CFG = {"code": "ara", "name": "Standard Arabic", "title": brand.deck_title("Standard Arabic", "Core 2000"),
       "file": brand.file_name("Standard Arabic", "Core 2000"), "template": "Right-to-left", "bcp47": "ar", "size": 2000,
       "sentence_note": "each card names the source of its sentence: a Tatoeba number and contributor, or a Global Voices story."}
WEIGHTS = {"tatoeba": 0.6, "gv": 0.4}        # share of each collection in a word's frequency, whatever its size
USER_POWER = 0.6                             # one Tatoeba contributor wrote 30% of the sentences: damp big contributors

# Sentences in a spoken variety, which Tatoeba also files under Arabic
DIALECT = re.compile(r"(?<![\u0621-\u0652])(?:[وف]?(?:اللي|مش|مو|مب|عشان|علشان|عايز\S*|عاوز\S*|بدي|بدك|بدو|شو|ليش|ليه|فين|وين|إيه|ايه|إزاي|ازاي|دلوقتي|"
                     r"هلق|هلأ|كمان|بتاع\S*|ديال\S*|كده|كدا|هيك|منيح\S*|كويس\S*|برشا|بزاف|واش|راني|راك|علاش|شنو|زي|احنا|إحنا|لسه|لسا|"
                     r"مافي|مفيش|فيش|أيوه|ايوه|يلا|النهارده|امبارح|إمبارح|عم|دي|ده))(?![\u0621-\u0652])")

BOILERPLATE = re.compile("الأصوات العالمية|المشاع الإبداعي|فليكر|تغطيتنا|حقوق الصورة|الصورة من")      # Global Voices' own notes and photo credits


# ------------------------------------------------------------------ spelling
def bare(w):
    """A word without vowel marks, hamzas kept."""
    return VOWEL_MARKS.sub("", clean(w)).replace("ٱ", "ا")


def letters(w):
    """[(letter, its marks)]"""
    out = []
    for c in unicodedata.normalize("NFC", w):
        if VOWEL_MARKS.match(c):
            if out:
                out[-1][1].add(c)
        else:
            out.append((c, set()))
    return out


def clash(written, vowelled):
    """How far the marks a writer put on a token disagree with a vowelled form of the same letters (case endings aside)."""
    if len(written) != len(vowelled):
        return 0
    bad = 0
    for (_, a), (_, b) in list(zip(written, vowelled))[:-1]:
        if "\u0651" in a and "\u0651" not in b:
            bad += 3
        va, vb = a & set("\u064e\u064f\u0650\u0652"), b & set("\u064e\u064f\u0650\u0652")
        if va and vb and va != vb:
            bad += 2
    return bad


# ------------------------------------------------------------------ dictionary
NOT_FORMS = {"romanization", "table-tags", "inflection-template", "noun-from-verb", "participle", "definite", "canonical",
             "obsolete", "archaic", "elative", "misspelling", "class"}
ONLY_FORM = re.compile(r"(?i)^(?:(?:active |passive )?participle|verbal noun|(?:feminine|masculine|common|broken|sound)?[\w /-]*(?:singular|plural|dual)|"
                       r"instance noun|singulative|alternative [\w ]*|construct state|female equivalent|elative(?: degree)?|contraction|passive|[\w-]+ form) of\b")


def verb_reading(e, past):
    """'kataba / yaktubu' from the dictionary's heading"""
    m = re.search(r"non-past [^\s()]+ \(([^()]+)\)", next((h["expansion"] for h in e.get("head_templates", [])), ""))
    return past + (" / " + short(m.group(1)) if m else "")


def short(r):
    """Our letters: ḏ and ṯ as dh and th, no glottal stop at the start"""
    return re.sub("(?<![^ (])'", "", roman(r).replace("ḏ", "dh").replace("ṯ", "th"))


def load_dictionary():
    """{key: entry}: one entry for each vowelled word and kind (verb, noun, name). An entry holds the glosses of every
    dictionary section with that spelling, and its written forms."""
    words = {}
    with gzip.open(os.path.join(DATA, "wiktionary", "ara.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            pos = e.get("pos")
            if (pos in SKIP_POS and pos != "name") or pos == "interfix" or not WORD_RE.fullmatch(e.get("word", "")):
                continue
            good, refs = [], []
            for s in e.get("senses", []):
                glosses = [g for g in s.get("glosses", []) if g]
                if not glosses or set(s.get("tags", [])) & (SKIP_TAGS | {"Classical", "Quranic"}):
                    continue
                g = glosses[0] if len(glosses) == 1 else glosses[-1]
                if s.get("form_of") or s.get("alt_of") or ONLY_FORM.match(g):
                    refs.append((s.get("form_of") or s.get("alt_of") or [{}])[0].get("word", ""))
                    if ";" in g or ":" in g:
                        good.append(re.split("[;:]", g, maxsplit=1)[1].strip())
                else:
                    good.append(g)
            canon = [x["form"] for x in e.get("forms", []) if "canonical" in x.get("tags", [])]
            shown = clean(canon[0]).split(" ")[0] if canon and WORD_RE.match(canon[0]) else e["word"]
            verbal = next((r for r in refs if r), "")
            if not good and not (verbal and re.match("(?i)verbal noun|.*participle", " ".join(g for s in e["senses"] for g in s.get("glosses", [])[-1:]))):
                continue
            kind = "v" if pos == "verb" else "name" if pos == "name" else "n"
            stem = re.sub("[\u064b-\u0650\u0652]+$", "", shown)
            key = f"{kind}:{stem}"
            rd = short(next((x["form"] for x in e.get("forms", []) if "romanization" in x.get("tags", [])), ""))
            w = words.setdefault(key, {"key": key, "kind": kind, "shown": stem if kind != "v" else shown, "bare": bare(shown), "groups": [], "pos": [], "of": [],
                                       "reading": "", "forms": {}, "audio": set(), "plural": ""})
            w["groups"].append(good)
            w["pos"].append(pos)
            w["of"] += [verbal] if verbal else []
            w["audio"] |= {s["audio"] for s in e.get("sounds", []) if s.get("audio")}
            if not w["reading"] and rd:
                w["reading"] = verb_reading(e, rd) if kind == "v" else rd
            head = " ".join(h.get("expansion", "") for h in e.get("head_templates", [])[:1])
            m = re.search(r"plural [^\s()]+ \(([^()]+)\)", head)
            if m and not w["plural"]:
                w["plural"] = short(m.group(1))
            for x in e.get("forms", []):
                tags = set(x.get("tags", []))
                t = clean(x.get("form", ""))
                if tags & NOT_FORMS or not tags or not WORD_RE.fullmatch(t):
                    continue
                cost = 1.2 * ("passive" in tags) + 0.4 * ("dual" in tags) + 0.5 * ("imperative" in tags)
                cost += 0.3 * ("feminine" in tags and "plural" in tags and kind == "v") + 0.6 * ("second-person" in tags and "feminine" in tags)
                b = bare(t)
                old = w["forms"].get(b)
                if old is None or cost < old[0]:
                    w["forms"][b] = (cost, {t} | (old[1] if old else set()), "imperfective" in tags or "non-past" in tags, "construct" in tags)
                else:
                    old[1].add(t)
            w["forms"].setdefault(w["bare"], (0, {shown}, False, False))
    return words


def regular_forms(words):
    """Feminines and sound plurals the dictionary's tables leave out: معين -> معينة, مظاهرة -> مظاهرات."""
    for w in words.values():
        b, forms = w["bare"], w["forms"]
        if w["kind"] != "n" or len(b) < 4:
            continue
        extra = [b[:-1] + "ات"] if b.endswith("ة") else []
        if "adj" in w["pos"] or "adjective" in w["pos"] or w.get("added"):
            extra = [b + "ة", b + "ات", b + "ون", b + "ين"]
        elif b[0] == "م" and b[-1] not in "ةىءا":
            extra = [b + "ون", b + "ين", b + "ات"]
        for f in extra + [b + "ا"] * (b[-1] not in "ةىءا"):
            forms.setdefault(f, (0.5, {f}, False, False))


# ------------------------------------------------------------------ taking tokens apart
ENDINGS = ["ني", "ي", "ك", "ه", "ها", "نا", "كم", "كما", "كن", "هم", "هما", "هن"]
PREFIXES = {"": 0, "ال": 0.1, "بال": 0.3, "لل": 0.3, "كال": 0.7, "ب": 0.6, "ل": 0.7, "ك": 1.3}
CLOSED = {}      # filled from overrides/ara_forms.tsv


class Tokens:
    def __init__(self, words, fixed):
        """fixed: {token: key, or '-' to leave it out}"""
        self.words, self.fixed = words, fixed
        self.exact, self.loose = collections.defaultdict(dict), collections.defaultdict(dict)
        for k, w in words.items():
            for form, (cost, vowelled, present, _) in w["forms"].items():
                self.exact[form][k] = (cost, vowelled, present)
                f = fold(form)
                if cost < self.loose[f].get(k, (99,))[0]:
                    self.loose[f][k] = (cost, vowelled, present)

    def bases(self, t, end):
        """Spellings the word may have without the ending attached: مدرستـ -> مدرسة, مستواه -> مستوى, أصدقاؤه -> أصدقاء."""
        b = t[:-len(end)] if end else t
        out = [b]
        if end:
            if b.endswith("ت"):
                out.append(b[:-1] + "ة")
            if b.endswith("ا"):
                out.append(b[:-1] + "ى")
            if b.endswith("ي"):
                out.append(b[:-1] + "ى")
            if b.endswith("و"):
                out.append(b + "ا")
            if b[-1:] in ("ئ", "ؤ"):
                out.append(b[:-1] + "ء")
        return out

    @functools.lru_cache(None)
    def analyse(self, raw):
        """{key: cost} for a token as written, marks included."""
        t = bare(raw)
        marks = letters(clean(raw)) if VOWEL_MARKS.search(raw) else None
        best = {}

        def look(s, extra, verb_only=False, noun_only=False, present=False, offset=0, table=None):
            for k, (cost, vowelled, is_present) in (self.exact if table is None else table).get(s, {}).items():
                kind = self.words[k]["kind"]
                if (verb_only and kind != "v") or (noun_only and kind == "v") or (present and not is_present):
                    continue
                c = cost + extra
                if marks and len(s) + offset <= len(marks):
                    c += min(clash(marks[offset:offset + len(s)], letters(v)) for v in vowelled)
                if c < best.get(k, 99):
                    best[k] = c

        for strict in (True, False):
            table, penalty = (self.exact, 0) if strict else (self.loose, 0.8)
            form = (lambda x: x) if strict else fold
            for conj, c0 in (("", 0), ("و", 0.4), ("ف", 0.7), ("أ", 1.6)):
                if conj and not (t.startswith(conj) and len(t) > len(conj) + 1):
                    continue
                r0 = t[len(conj):]
                for pre, c1 in PREFIXES.items():
                    if not r0.startswith(pre) or len(r0) - len(pre) < 2:
                        continue
                    r, off = r0[len(pre):], len(conj) + len(pre)
                    c = c0 + c1 + penalty
                    look(form(r), c + (0 if pre else 0), noun_only=bool(pre) and pre != "ل", present=pre == "ل" and False, offset=off, table=table)
                    if pre == "لل" and r[:1] != "ل":
                        look(form("ل" + r), c, noun_only=True, offset=off - 1, table=table)     # لليل = ل + الليل
                    if pre in ("", "ب", "ل", "ك"):
                        for end in ENDINGS:
                            if r.endswith(end) and len(r) - len(end) >= 2:
                                for i, b in enumerate(self.bases(r, end)):
                                    look(form(b), c + 0.6 + 0.1 * i, noun_only=pre in ("ب", "ك"), offset=off, table=table)
                if r0.startswith("س") and r0[1:2] in ("ي", "ت", "ن", "أ", "ا"):
                    r, off, c = r0[1:], len(conj) + 1, c0 + 0.3 + penalty
                    look(form(r), c, verb_only=True, present=True, offset=off, table=table)
                    for end in ENDINGS:
                        if r.endswith(end) and len(r) - len(end) >= 2:
                            for b in self.bases(r, end):
                                look(form(b), c + 0.6, verb_only=True, present=True, offset=off, table=table)
            if best and min(best.values()) < 2:
                break
        if not best:
            return {}
        low = min(best.values())
        return {k: c - low for k, c in best.items() if c <= low + 2.5}


# ------------------------------------------------------------------ English side
IRREGULAR = dict(x.split("=") for x in """ate=eat eaten=eat slept=sleep wrote=write written=write bought=buy brought=bring sold=sell drank=drink drunk=drink
ran=run sat=sit stood=stand spoke=speak spoken=speak broke=break broken=break drove=drive driven=drive rode=ride fell=fall fallen=fall kept=keep met=meet
paid=pay sent=send spent=spend taught=teach wore=wear won=win lost=lose heard=hear held=hold caught=catch chose=choose chosen=choose began=begin begun=begin
built=build drew=draw drawn=draw flew=fly forgot=forget forgotten=forget forgave=forgive grew=grow grown=grow hid=hide hidden=hide led=lead lent=lend lit=light
rang=ring rose=rise risen=rise sang=sing sank=sink stole=steal stolen=steal swam=swim threw=throw thrown=throw woke=wake left=leave became=become found=find
died=die lying=lie dying=die men=man women=woman people=person children=child feet=foot teeth=tooth lives=life wives=wife understood=understand meant=mean
shook=shake shot=shoot sought=seek struck=strike swore=swear tore=tear bit=bite blew=blow dug=dig fed=feed fought=fight fled=flee froze=freeze laid=lay
slid=slide wept=weep better=good best=good worse=bad worst=bad more=many most=many me=i him=he her=she us=we them=they these=this those=that
my=i his=he our=we their=they your=you its=it""".split())
STOP = set("the a an to of or and in on at for with by from as that which who is be it one's someone something somebody sb sth etc used not very form his her".split())


@functools.lru_cache(None)
def stem(w):
    w = IRREGULAR.get(w) or EN_BASE.get(w, w)
    for end in ("ing", "ied", "ies", "ed", "es", "s", "ly", "er"):
        if w.endswith(end) and len(w) - len(end) >= 3 and not w.endswith("ss"):
            w = w[:-len(end)] + ("y" if end in ("ied", "ies") else "")
            break
    w = re.sub(r"([bdgklmnprt])\1$", r"\1", w)
    return w[:-1] if w.endswith("e") and len(w) > 3 else w


def english_stems(text):
    return {stem(w) for w in re.findall(r"[a-z]+", re.sub(r"\([^)]*\)", " ", text.lower().replace("’", "'")).replace("'s", " ").replace("n't", " not"))}


# ------------------------------------------------------------------ hand-written lists
def rows_of(name):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", name)
    if not os.path.exists(path):
        raise FileNotFoundError(f"overrides/{name} is missing. It holds most of the deck's words, so it is not in the public repo.")
    with open(path, encoding="utf-8") as f:
        return [(line.rstrip("\n").split("\t") + [""] * 4)[:4] for line in f if line.strip() and not line.startswith("#")]


def key_of(word, pos):
    return ("v:" if pos == "verb" else "n:") + re.sub("[\u064b-\u0650\u0652]+$", "", clean(word))


def load_written(words):
    """overrides/ara.tsv: vowelled word, meaning, part of speech, reading. A meaning of '-' leaves the word out; an empty
    one keeps the dictionary's. Words the dictionary lacks are added."""
    out = {}
    for word, meaning, pos, reading in rows_of("ara.tsv"):
        k = key_of(word, pos)
        out[k] = (word, meaning, pos, reading)
        if meaning == "-":
            words.pop(k, None)
        if k not in words and meaning != "-":
            words[k] = {"key": k, "kind": k[0], "shown": word, "bare": bare(word), "groups": [[meaning]], "pos": [pos], "of": [], "reading": reading,
                        "forms": {bare(word): (0, {word}, False, False)}, "audio": set(), "plural": "", "added": True}
    return out


def load_forms(words):
    """overrides/ara_forms.tsv: tokens (space separated, unvowelled), then the vowelled word they belong to with 'v:' before a verb,
    or '-' to leave them out."""
    out = {}
    for tokens, target, _, _ in rows_of("ara_forms.tsv"):
        k = "-" if target == "-" else key_of(target[2:], "verb") if target.startswith("v:") else key_of(target, "")
        if k != "-" and k not in words:
            raise KeyError(f"ara_forms.tsv: {target} is not in the dictionary or ara.tsv")
        for t in tokens.split(" "):
            out[t.lstrip("+")] = k
            if t[0] == "+":
                out.setdefault("و" + t[1:], k)
                out.setdefault("ف" + t[1:], k)
    return out


# ------------------------------------------------------------------ sentences
def load_sentences():
    pairs, everything = load_tatoeba("ara")
    english = {p["id"]: p for p in pairs}
    out = []
    for sid, (text, user) in everything.items():
        p = english.get(sid)
        out.append({"id": sid, "src": "tatoeba", "text": clean(text), "en": p["en"] if p else "", "user": user, "group": user,
                    "credit": f"Tatoeba #{sid} ({user})" + (f" / #{p['en_id']} ({p['en_user']})" if p else "")})
    with open(os.path.join(DATA, "arabic", "sentences.tsv"), encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            out.append({"id": r["id"], "src": "gv", "text": clean(r["text"]), "en": r["english"], "user": "", "credit": r["credit"], "group": r["credit"]})
    seen, keep = set(), []
    for p in out:
        if DIALECT.search(VOWEL_MARKS.sub("", p["text"])) or BOILERPLATE.search(p["text"]) or p["text"] in seen:
            continue
        seen.add(p["text"])
        keep.append(p)
    return keep


MISSPELT = re.compile("(?<![\u0621-\u0652])(?:"
                      "شئ|شى|فى|لكى|التى|الذى|هى|أولائك|أسوء|آخرى|يبدوا|لاكن|هاذا|هذة|انشاء|ماهو|"
                      "[لأ]ن (?:لا )?(?:[يتن]|أ)نس|لم (?:[يتنأ])\\S*ى|لم [يت]أتي|لن [يت]أتِ|كلتا? من هما|"
                      "(?:ثلاثة|أربعة|خمسة|ستة|سبعة|ثمانية|تسعة|عشرة) (?:سنوات|مرات|ساعات|دقائق|ليال|ليالي|لغات)|أربعة عشر سنة"
                      ")(?![\u0621-\u0652])")
# readable but carelessly typed: missing hamzas, spaces before punctuation, no full stop
CARELESS = re.compile("(?<![\u0621-\u0652])(?:ان|انا|انه|انها|الى|اذا|اي|انت|او|اريد|احب|اعتقد|احتاج|اعرف|اخي|ايضا|الارض|لازال)(?![\u0621-\u0652])|\\s[.،؟!]|\u0671|,")
# news and quarrels that a general deck should show only when nothing calmer is available
HARSH = re.compile(r"(?i)\b(?:kill|behead|putin|murder|die[sd]?\b|dead|death|corpse|bod(?:y|ies) of|rape|suicid|hitler|nazi|jew|israel|gaza|palestin|hamas|terror|sex|gay\b|bomb|gun|weapon|"
                   r"blood|bouteflika|tebboune|christ|jesus|allah|god\b|islam|muslim|quran|qur'an|hijab|western sahara|assault|abus|tortur|violen|arrest|prison|crime|criminal|cancer|"
                   r"hates?\b|stupid|drunk|drug|pregnan|affair\b|regime|revolution|protest)")
NAMES = {"Tom": "توم", "Mary": "ماري", "Sami": "سامي", "Layla": "ليلى", "Ziri": "زيري", "Rima": "ريمة", "Yanni": "ياني", "Skura": "سكور", "Fadil": "فاضل", "Mennad": "مناد", "Dan": "دان"}


def same_names(p):
    """False when the Arabic is about سامي and the English about Tom: the pair was linked through a third sentence."""
    t = bare(p["text"])
    return all((ar in t) == bool(re.search(rf"\b{en}\b", p["en"])) for en, ar in NAMES.items() if en != "Dan" or "Dan" in p["en"])


def presentable(p):
    """Can the pair be shown on a card? One whole short sentence, no foreign letters or notes."""
    t, en = p["text"], p["en"]
    if not en or MISSPELT.search(bare(t)) or t[0] in ".,،-" or not same_names(p):
        return False
    if re.search(r"[A-Za-z@#*|_\[\]()/<>{}=]|\d{3}|\.\.|…", t) or re.search(r"[@#*|_\[\]()<>{}=]|\.\.|…|https?:", en):
        return False
    if t.count('"') % 2 or en.count('"') % 2 or t.endswith((":", "،", ",", ";", "؛")) or len(re.findall(r"[.!?؟](?=\s)", t)) > 1:
        return False
    if p["src"] == "gv" and (t[-1:] not in ".!؟?" or en[-1:] not in ".!?" or (t[-1:] in "؟?") != (en[-1:] == "?")):
        return False
    a, b = len(WORD_RE.findall(t)), len(en.split())
    return p["src"] == "tatoeba" or 0.45 <= a / max(b, 1) <= 1.2


def tokens_of(text):
    return [(m.group(), m.span()) for m in WORD_RE.finditer(text) if bare(m.group())]


# ------------------------------------------------------------------ recordings
SPOKEN_VARIETY = re.compile(r"\((?!ara)[a-z]{3}\)")      # LL-Q29919 (arz): not Standard Arabic
NOUN_SPEAKER = "Nhaily Mustapha"      # read a list of nouns and particles; Wiktionary puts some of them under a verb (سبب 'cause')


def recordings(words, w_audio):
    """Recordings are named without vowels, and the one for قدم may say qadam 'foot' or qaddama 'to present'. So a word takes
    a recording that Wiktionary lists under that very word and no look-alike, one named with the word's own vowels, or,
    when its spelling is unmistakable, any recording of that spelling."""
    owners = collections.defaultdict(set)
    for k, w in words.items():
        for f in w["audio"]:
            owners[f.replace("_", " ")].add(k.replace("name:", "n:"))

    def find(key, word, alone):
        for name in (word, bare(word)):
            for a in w_audio.get(name, []):
                owner = owners.get(a["file"].replace("_", " "))
                if SPOKEN_VARIETY.search(a["file"]) or key[0] == "v" and a["artist"].startswith(NOUN_SPEAKER):
                    continue
                if owner == {key.replace("name:", "n:")} or not owner and (alone or VOWEL_MARKS.search(name)):
                    return a
    return find


def unmistakable(words, entries, surfaces):
    """Keys of the words whose spelling is no other dictionary word's, nor often a form of one."""
    total, lemmas = collections.Counter(), collections.Counter(w["bare"] for w in words.values() if w["kind"] != "name")
    for c in surfaces.values():
        total.update(c)
    return {e["key"] for e in entries if lemmas[bare(e["word"])] <= 1
            and surfaces[e["key"]][bare(e["word"])] >= 0.95 * total[bare(e["word"])] > 0}


def build():
    code, cfg = "ara", CFG
    words = load_dictionary()
    written = load_written(words)
    fixed = load_forms(words)
    regular_forms(words)
    tok = Tokens(words, fixed)
    print(f"ara: {len(words)} dictionary words, {len(tok.exact)} written forms")

    sents = load_sentences()
    for p in sents:
        p["toks"] = tokens_of(p["text"])
        p["weight"] = 1.0
        p["stems"] = english_stems(p["en"]) if p["en"] else set()
        p["caps"] = {w for w in re.findall(r"[A-Z][a-z]+", p["en"])}
    by_user = collections.Counter()
    for p in sents:
        by_user[p["src"], p["user"]] += len(p["toks"])
    size = collections.Counter()
    for p in sents:
        n = by_user[p["src"], p["user"]]
        p["weight"] = max(n, 1) ** (USER_POWER - 1) if p["src"] == "tatoeba" else 1.0
        size[p["src"]] += p["weight"] * len(p["toks"])
    for p in sents:
        p["weight"] *= WEIGHTS[p["src"]] / size[p["src"]] * 1e6

    # names: tokens whose translations hold one capitalised word far more often than chance (سامي 'Sami', also 'lofty')
    lower, caps, together, seen = collections.Counter(), collections.Counter(), collections.defaultdict(collections.Counter), collections.Counter()
    for p in sents:
        if p["en"]:
            lower.update(w for w in set(re.findall(r"[a-z]+", p["en"])))
            caps.update(p["caps"])
            for t in {bare(t) for t, _ in p["toks"]}:
                for x in {t, t[1:] if t[0] in "ولبف" and len(t) > 3 else t}:
                    seen[x] += 1
                    together[x].update(p["caps"])
    name_for = collections.defaultdict(set)
    for t, c in together.items():
        for w, n in c.most_common(3):
            if n >= 3 and lower[w.lower()] < 0.15 * caps[w] and n >= 0.25 * seen[t] and n >= 0.12 * caps[w]:
                name_for[t].add(w)
    for t in list(name_for):                      # adjectives and nouns of nationality are vocabulary: ياباني 'Japanese'
        glosses = " ".join(g for k in tok.analyse(t) if words[k]["kind"] != "name" for gl in words[k]["groups"] for g in gl)
        name_for[t] = {w for w in name_for[t] if not re.search(rf"\b{w}\b", glosses)}

    df = collections.Counter(s for p in sents if p["en"] for s in p["stems"])
    n_en = sum(1 for p in sents if p["en"])
    idf = {s: min(6.0, math.log(n_en / c)) for s, c in df.items()}
    gloss_stems = {}
    for k, w in words.items():
        text = [written[k][1]] if k in written and written[k][1] not in ("", "-") else [g for gl in w["groups"] for g in gl][:12]
        gloss_stems[k] = english_stems(" ".join(text)) - {stem(x) for x in STOP}
    for k, w in words.items():                    # a verbal noun or participle without a meaning of its own borrows its verb's
        if not gloss_stems[k]:
            for v in w["of"]:
                v = "v:" + re.sub("[\u064b-\u0650\u0652]+$", "", clean(v))
                gloss_stems[k] |= gloss_stems.get(v, set())

    def options(t):
        b = bare(t)
        if b in fixed:
            return fixed[b]
        return tok.analyse(t if VOWEL_MARKS.search(t) else b)

    prior = collections.Counter()
    unknown = collections.Counter()
    for turn in range(4):
        total = sum(prior.values()) or 1
        count = collections.Counter()
        for p in sents:
            keys = []
            for t, _ in p["toks"]:
                o = options(t)
                if isinstance(o, str):
                    keys.append(o)
                    if o != "-":
                        count[o] += p["weight"]
                    continue
                b = bare(t)
                if p["caps"] & (name_for.get(b, set()) | (name_for.get(b[1:], set()) if b[0] in "ولبف" else set())):
                    keys.append("-")
                    continue
                if not o:
                    keys.append("?" + b)
                    if turn == 3:
                        unknown[b] += p["weight"]
                    continue
                if len(o) == 1:
                    k = next(iter(o))
                else:
                    def score(k):
                        hit = max((idf.get(s, 0) for s in gloss_stems[k] & p["stems"]), default=0)
                        return 0.9 * hit - 1.3 * o[k] + 1.5 * (k in written) + 0.8 * math.log((prior[k] + 0.5) / total * 1e6 + 0.5 if turn else 1)
                    k = max(o, key=lambda k: (score(k), k))
                keys.append(k)
                count[k] += p["weight"]
            p["keys"] = keys
        prior = count
    cnt = prior
    surfaces, spread, by_key = collections.defaultdict(collections.Counter), collections.defaultdict(set), collections.defaultdict(list)
    for p in sents:
        for i, k in enumerate(p["keys"]):
            if k[0] in "-?":
                continue
            surfaces[k][bare(p["toks"][i][0])] += p["weight"]
            spread[k].add(p["group"])
            if p["en"]:
                by_key[k].append((p, i))
    for k in cnt:                                 # used by one or two writers only: usually a topic word
        cnt[k] *= {1: 0.2, 2: 0.5, 3: 0.8}.get(len(spread[k]), 1)

    stats = EnglishStats([p for p in sents if p["en"]])
    out, rank_of = [], {}
    for k, c in cnt.most_common():
        w = words[k]
        if w["kind"] == "name" and k not in written or not word_ok(code, w["bare"]):
            continue
        hand = written.get(k)
        if hand and hand[1] == "-":
            continue
        profile = english_profile([p for p, _ in by_key[k]], stats)
        mean, idx = best_meaning(w["groups"], profile)
        idx = max(idx, 0)
        if not mean and not (hand and hand[1]):
            mean = "?? " + " ".join(w["of"][:2]) + " " + ", ".join(x for x, _ in sorted(profile.items(), key=lambda x: -x[1])[:4])
        reading = w["reading"]
        if w["plural"] and w["pos"][idx] in ("noun", "adj") and not re.search("(āt|ūn|īn)a?$", w["plural"]):
            reading += f" (pl. {w['plural']})"
        e = {"word": w["shown"], "reading": reading, "pos": POS_NAMES.get(w["pos"][idx], w["pos"][idx]), "meaning": mean, "key": k, "count": c, "tags": []}
        if hand:
            e["word"] = hand[0]
            e["meaning"], e["pos"], e["reading"] = hand[1] or mean, hand[2] or e["pos"], hand[3] or reading
            if hand[1]:
                e["tags"].append("meaning_edited")
        out.append(e)
        e["rank"] = rank_of[k] = len(out)
        if len(out) >= int(cfg["size"] * POOL):
            break

    # example sentences: rare words choose first, common words have plenty
    s_audio, w_audio = load_tatoeba_audio(code), load_commons_audio(code)
    recording = recordings(words, w_audio)
    alone = unmistakable(words, out, surfaces)
    blocked, used, shown = blocked_ids(code), collections.Counter(), {}

    def pick(e, again):
        mw, best = english_stems(re.sub(r"\([^)]*\)", "", e["meaning"])) - {stem(x) for x in STOP}, None
        first = bare(e["word"])
        for p, i in by_key.get(e["key"], []):
            n = len(p["toks"])
            if not 3 <= n <= 14 or p["id"] in blocked or used[p["text"]] > again:
                continue
            if p["id"] not in shown:
                shown[p["id"]] = presentable(p) and sentence_ok(code, p)
            if not shown[p["id"]]:
                continue
            miss = bool(mw) and not mw & p["stems"]
            hard = sum(1 for x in p["keys"] if x != "-" and rank_of.get(x, 10**6) > max(2000, e["rank"]))
            t = bare(p["toks"][i][0])
            score = (6 * miss + 1.5 * hard + 2.5 * (p["src"] == "gv") - 2 * (p["id"] in s_audio) + 0.5 * abs(n - 6) + 2 * used[p["text"]]
                     + 3 * bool(HARSH.search(p["en"])) + 2 * bool(CARELESS.search(p["text"])) + 0.7 * (p["text"][-1] not in ".!؟\"»")
                     + 1.5 * (p["src"] == "gv" and p["text"][0] in "وف") + 0.8 * (t not in (first, "ال" + first)), len(p["text"]), p["id"])
            if best is None or score < best[0]:
                best = (score, p, p["toks"][i][1])
        return best

    for e in sorted(out, key=lambda e: len(by_key.get(e["key"], []))):
        best = pick(e, 0) or pick(e, 1)
        if best:
            (s, _, _), p, (a, b) = best
            t = p["text"]
            used[t] += 1
            e["sentence"] = esc(t[:a]) + "<b>" + esc(t[a:b]) + "</b>" + esc(t[b:])
            e["cloze"] = esc(t[:a]) + '<span class="blank">' + "_" * max(3, b - a) + "</span>" + esc(t[b:])
            e["sentence_en"], e["credit"], e["sid"], e["miss"] = p["en"], p["credit"], p["id"], s >= 5.5
            if p["id"] in s_audio:
                e["sent_audio"] = s_audio[p["id"]]
        e["word_audio"] = recording(e["key"], e["word"], e["key"] in alone)
        e["tags"] = ([e["pos"].replace(" ", "_")] if e["pos"] else []) + e["tags"]
    out = finalize(out, cfg["size"])
    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)      # the audio step looks for recordings of these
    with open(os.path.join(DATA, "wanted", "ara.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(x for e in out for x in [e["word"]] + [bare(e["word"])] * (e["key"] in alone)) + "\n")

    # for reviewing the word list
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    with open(f"{d}/word_forms.tsv", "w", encoding="utf-8") as f:
        f.write("rank\tword\tper million\tsentence\ttokens counted\n")
        for e in out:
            f.write(f"{e['rank']}\t{e['word']}\t{e['count']:.0f}\t{e.get('sid', '')}{' MISS' if e.get('miss') else ''}\t" +
                    " ".join(f"{t}:{n:.0f}" for t, n in surfaces[e["key"]].most_common(8)) + "\n")
    with open(f"{d}/unmatched.tsv", "w", encoding="utf-8") as f:
        f.writelines(f"{t}\t{n:.0f}\n" for t, n in unknown.most_common(800))
    with open(f"{d}/names.txt", "w", encoding="utf-8") as f:
        f.writelines(f"{t}\t{' '.join(sorted(w))}\n" for t, w in sorted(name_for.items(), key=lambda x: -seen[x[0]]) if w)

    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Meanings, vowelled spellings, word forms and romanisation"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("Global Voices, via OPUS", "https://opus.nlpl.eu/GlobalVoices", "CC BY 3.0", "Word frequencies, example sentences and translations"),
    ]
    people = set()
    for e in out:
        if e.get("sent_audio"):
            people.add((e["sent_audio"]["user"], e["sent_audio"]["licence"], "sentence recordings on Tatoeba"))
        if e.get("word_audio"):
            a = e["word_audio"]
            people.add((a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}"))
    return cfg, out, sources, sorted(people)
