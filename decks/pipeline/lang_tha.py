"""Thai: words ranked over Tatoeba, dialogues, read-aloud sentences, reviews and Wikipedia; meanings and tone-marked
romanisation from English Wiktionary (via kaikki.org), audio from Tatoeba and Wikimedia Commons.

Thai is written without spaces between words, so sentences are split first (see Splitter): of all the ways to cut a
sentence into dictionary words, the likeliest one is taken, given how often each word turns up in the whole collection."""
import collections, csv, gzip, json, math, os, re
from pythainlp.corpus import thai_words
from pythainlp.tokenize.tcc import tcc_pos
from pythainlp.util import normalize
import brand
from common import OUT, DATA, POOL, EnglishStats, apply_overrides, best_meaning, blocked_ids, english_profile, esc, \
    finalize, load_commons_audio, load_overrides, load_tatoeba, load_tatoeba_audio, meaning_words, sentence_ok, word_ok, \
    words_of
from lang_wikt import POS_NAMES, SKIP_POS, SKIP_TAGS

CFG = {"code": "tha", "name": "Thai", "title": brand.deck_title("Thai", "Core 2000"),
       "file": brand.file_name("Thai", "Core 2000"), "template": "Southeast Asian (no spaces)", "bcp47": "th", "size": 2000,
       "sentence_note": "each card names the source of its sentence: a Tatoeba number and contributor, or the part of the "
                        "SCB-MT collection and the line number in it."}
# How much each kind of text counts towards a word's frequency, whatever its size.
WEIGHTS = {"tatoeba": 0.30, "talk": 0.22, "voice": 0.26, "review": 0.12, "wiki": 0.10}
SOURCE_COST = {"tatoeba": 0, "talk": 1.5, "voice": 4, "review": 5}      # example sentences: Tatoeba first
THAI = re.compile(r"[\u0e01-\u0e2e\u0e30-\u0e3a\u0e40-\u0e45\u0e47-\u0e4e]+")   # leaves out ฯ, ๆ, ฿ and digits
SHORT = re.compile(r"(?:(?<![\u0e00-\u0e7f])|(?<=\.)|(?<=ใน|ปี)|(?<=เมื่อ))(?:[ก-ฮ]{1,2}\.)+")   # ค.ศ., พ.ศ., น.: abbreviations
UNKNOWN = "\0"                                       # marks a stretch that is in no dictionary (mostly foreign names)


def fold(s):
    """One spelling for marks typed in different orders (นํ้า, น้ํา and น้ำ), without invisible characters."""
    return re.sub(r"[\u200b-\u200f\ufeff]", "", normalize(s)) if s else ""


# ------------------------------------------------------------------ word splitting
class Splitter:
    """Splits text into the likeliest sequence of dictionary words. A cut may not fall inside a character cluster
    (a consonant with its vowel signs and tone mark). Word likelihoods come from the text itself: the first pass takes
    the fewest words, and each later pass counts the words of the one before."""
    def __init__(self, vocab, extra=()):
        self.vocab = set(vocab) | set(extra)
        self.longest = max(map(len, self.vocab))
        self.cost = {w: 10.0 if w in vocab else 14.0 for w in self.vocab}
        self.cache, self.cuts = {}, {}

    def run(self, s):
        """[word, ...] for a stretch of Thai letters; unknown stretches start with UNKNOWN."""
        if s in self.cache:
            return self.cache[s]
        cuts = self.cuts.get(s) or self.cuts.setdefault(s, [0] + sorted(tcc_pos(s)))
        ok = set(cuts)
        best = {0: (0.0, None, False)}
        for n, i in enumerate(cuts[:-1]):
            if i not in best:
                continue
            c0 = best[i][0]
            for j in range(i + 1, min(len(s), i + self.longest) + 1):
                if j in ok:
                    c = self.cost.get(s[i:j])
                    if c is not None and (j not in best or c0 + c < best[j][0]):
                        best[j] = (c0 + c, i, True)
            j = cuts[n + 1]                          # one cluster outside the dictionary
            c = c0 + (9.0 if best[i][1] is not None and not best[i][2] else 22.0)
            if j not in best or c < best[j][0]:
                best[j] = (c, i, False)
        out, j = [], len(s)
        while j:
            _, i, known = best[j]
            if known:
                out.append(s[i:j])
            elif out and out[-1].startswith(UNKNOWN):
                out[-1] = UNKNOWN + s[i:j] + out[-1][1:]
            else:
                out.append(UNKNOWN + s[i:j])
            j = i
        self.cache[s] = out[::-1]
        return self.cache[s]

    def spans(self, text):
        for m in THAI.finditer(SHORT.sub(lambda m: "." * len(m.group()), text)):
            a = m.start()
            for w in self.run(m.group()):
                b = a + len(w.lstrip(UNKNOWN))
                yield w, (a, b)
                a = b

    def learn(self, texts, passes=4):
        for _ in range(passes):
            cnt = collections.Counter(w for t in texts for w, _ in self.spans(t) if w[0] != UNKNOWN)
            total = sum(cnt.values())
            self.cost = {w: -math.log((cnt[w] + (0.3 if w in cnt else 0.05)) / total) for w in self.vocab}
            self.cache = {}

    def drop_phrases(self, extra):
        """Take out the listed words that are just common words in a row (นะคะ, ในประเทศ), so their parts count."""
        common = math.log(20000)                     # a part must make up at least 1 word in 20,000
        gone = set()
        for w in extra:
            own = self.cost.pop(w)
            self.cache.pop(w, None)
            parts = self.run(w)
            if len(parts) > 1 and all(p[0] != UNKNOWN and len(p) > 1 and self.cost[p] < common for p in parts):
                gone.add(w)
            self.cache.pop(w, None)
            self.cost[w] = own
        for w in gone:
            del self.cost[w]
        self.vocab -= gone
        self.cache = {}
        return gone


# ------------------------------------------------------------------ dictionary
CLASSIFIER = re.compile(r"\s*\((?:[Cc]lassifier|⇒)[^)]*\)?|\s*⇒ all nouns.*$")
THAI_IN_GLOSS = re.compile(r"\s*\([^()]*[\u0e00-\u0e7f][^()]*(?:\([^()]*\)[^()]*)*\)|\s*[“\"]?[\u0e00-\u0e7f][\u0e00-\u0e7f ]*[”\"]?(?:\s*\([^()]*\))?")
SYNONYM = re.compile(r"^(?:\w+ )?synonym of ([\u0e00-\u0e7f]+)", re.I)
RESTATED = re.compile(r"^(?:agent|abstract) noun of [^:]*: ")
SPELLING = re.compile(r"^(?:alternative|nonstandard|informal|deliberate|colloquial|eye dialect|misspelling)\b.*\bof\b", re.I)


def tidy_gloss(g):
    g = CLASSIFIER.sub("", RESTATED.sub("", g))
    return THAI_IN_GLOSS.sub("", g).strip(" .;,:")


def romanised(e):
    return next((f["form"].strip() for f in e.get("forms", []) if "romanization" in f.get("tags", []) and f.get("form")), "")


def load_dictionary():
    """entries: {word: [entry]}; spellings: {other spelling: base word}; other: words used for splitting only (names);
    readings: {word: romanisation}, for names too."""
    entries, spellings, other, readings = collections.defaultdict(list), {}, set(), {}
    with gzip.open(os.path.join(DATA, "wiktionary", "tha.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            w = fold(e.get("word", ""))
            if not THAI.fullmatch(w):
                continue
            if romanised(e):
                readings.setdefault(w, romanised(e))
            if e.get("pos") == "name":
                other.add(w)
            if e.get("pos") in SKIP_POS:
                continue
            good = []
            for s in e.get("senses", []):
                tags, gl = set(s.get("tags", [])), [g for g in s.get("glosses", []) if g]
                tgt = fold((s.get("form_of") or s.get("alt_of") or [{}])[0].get("word") or "")
                if gl and tgt and not RESTATED.match(gl[-1]):
                    if SPELLING.match(gl[-1]) and not tags & {"obsolete", "archaic"} and THAI.fullmatch(tgt):
                        spellings.setdefault(w, tgt)
                    elif re.match(r"(?i)(abstract|agent) noun of", gl[-1]):
                        other.add(w)
                    continue
                if not gl or tags & SKIP_TAGS:
                    continue
                m = SYNONYM.match(gl[-1])
                g = "=" + fold(m.group(1)) if m else tidy_gloss(gl[-1])
                if g:
                    good.append(g)
            if good:
                entries[w].append(dict(e, _glosses=good))
    first = {w: next((g for e in es for g in e["_glosses"] if g[0] != "="), "") for w, es in entries.items()}
    for w, es in list(entries.items()):              # สุนัข 'synonym of หมา' gets the meaning of หมา
        for e in es:
            e["_glosses"] = list(filter(None, (first.get(g[1:], "") if g[0] == "=" else g for g in e["_glosses"])))
        entries[w] = [e for e in es if e["_glosses"]]
        if not entries[w]:
            del entries[w]
    return entries, {a: b for a, b in spellings.items() if a not in entries and a != b}, other - set(entries), readings


def load_forms():
    """overrides/tha_forms.tsv: word<TAB>base. '-' drops the word, '+' adds it to the splitting vocabulary only,
    '/' keeps the splitter from ever using it."""
    path, out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", "tha_forms.tsv"), {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            p = line.rstrip("\n").split("\t")
            if len(p) >= 2 and not line.startswith("#"):
                out[fold(p[0])] = fold(p[1])
    return out


PER_SOURCE = 50000                                   # sentences read of each kind of text, evenly spread


def load_more():
    rows = collections.defaultdict(list)
    with open(os.path.join(DATA, "thai", "sentences.tsv"), encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            rows[r["source"]].append(r)
    return [{"id": r["id"], "src": s, "text": fold(r["text"]), "en": r["english"] or "", "credit": r["credit"]}
            for s, rs in rows.items() for r in rs[:: max(1, round(len(rs) / PER_SOURCE))]]


# ------------------------------------------------------------------ build
def build():
    code, cfg = "tha", CFG
    entries, spellings, other, readings = load_dictionary()
    fixed, written = load_forms(), {fold(w): v for w, v in load_overrides(code).items()}
    for w, (mean, pos, rd) in written.items():       # words with a hand-written meaning that the dictionary lacks
        if mean != "-" and w not in entries:
            key = next((k for k, v in POS_NAMES.items() if v == pos), pos)
            entries[w] = [{"word": w, "_glosses": [mean], "pos": key}]
    never = {w for w, b in fixed.items() if b == "/"}
    vocab = (set(entries) | set(spellings) | other | set(fixed)) - never
    extra = {w for w in map(fold, thai_words()) if len(w) > 3 and THAI.fullmatch(w)} - never - vocab
    split = Splitter(vocab, extra)

    pairs, all_sents = load_tatoeba(code)
    for p in pairs:
        p.update(src="tatoeba", text=fold(p["text"]), credit=f"Tatoeba #{p['id']} ({p['user']}) / #{p['en_id']} ({p['en_user']})")
    more = load_more()
    texts = {s: [p["text"] for p in more if p["src"] == s] for s in WEIGHTS}
    texts["tatoeba"] = [fold(t) for t, _ in all_sents.values()]
    sample = [t for s in WEIGHTS for t in texts[s][:: max(1, len(texts[s]) // 9000)]]
    split.learn(sample, 2)
    split.drop_phrases(extra)
    split.learn(sample, 3)

    def base(w):
        w = fixed.get(w, spellings.get(w, w))
        w = fixed.get(w, w) if w != "-" else w
        return w if w in entries else None

    def compose(w):
        """Reading of a phrase the dictionary lacks, from its parts: สีแดง sǐi-dɛɛng."""
        own = split.cost.pop(w, None)
        split.cache.pop(w, None)
        parts = split.run(w)
        split.cache.pop(w, None)
        if own is not None:
            split.cost[w] = own
        rs = [readings.get(p) or written.get(p, ("", "", ""))[2] for p in parts]
        return "-".join(rs) if all(rs) else ""

    counts = {s: collections.Counter(w for t in ts for w, _ in split.spans(t)) for s, ts in texts.items()}
    share = {s: {t: WEIGHTS[s] * k / sum(c.values()) * 1e6 for t, k in c.items()} for s, c in counts.items()}
    raw = collections.Counter()                      # occurrences per million words, weighted by kind of text
    for c in share.values():
        raw.update(c)
    cnt, surfaces, by_kind = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    for t, c in raw.items():
        k = base(t)
        if k:
            cnt[k] += c
            surfaces[k][t] += round(c)
            by_kind[k].update({s: share[s].get(t, 0) / WEIGHTS[s] for s in share})
    for k in cnt:                                    # a word at home in one kind of text (pizza, crust) is a topic word
        top = max(by_kind[k].values()) / sum(by_kind[k].values())
        cnt[k] *= 1 - 0.7 * max(0, (top - 0.4) / 0.6)

    usable = pairs + [p for p in more if p["en"] and p["src"] in SOURCE_COST]
    stats = EnglishStats(usable)
    by_word = collections.defaultdict(list)
    for p in usable:
        p["spans"] = list(split.spans(p["text"]))
        for w, span in p["spans"]:
            by_word[w].append((p, span))

    out, rank_of, no_reading = [], {}, []
    for k, _ in cnt.most_common():
        if not word_ok(code, k) or written.get(k, ("",))[0] == "-":
            continue                                 # meaning '-' in the overrides: not a word to teach
        ents = entries[k]
        prof = english_profile([p for p, _ in by_word[k][:300]], stats)
        mean, idx = best_meaning([e["_glosses"] for e in ents], prof)
        if not mean:
            continue
        reading = romanised(ents[idx]) or next(filter(None, map(romanised, ents)), "") or readings.get(k) or compose(k)
        rank_of[k] = len(out) + 1
        out.append({"word": k, "reading": reading, "pos": POS_NAMES.get(ents[idx].get("pos"), ents[idx].get("pos", "")),
                    "meaning": mean, "rank": len(out) + 1, "key": k, "count": cnt[k], "prof": prof})
        if len(out) >= int(cfg["size"] * POOL):
            break
    apply_overrides(code, out)
    means = {e["key"]: meaning_words(e["meaning"]) for e in out}

    # example sentences
    s_audio, w_audio = load_tatoeba_audio(code), load_commons_audio(code)
    cards, blocked, used = {}, blocked_ids(code), set()

    def agreement(p):
        """Share of the sentence's words whose meaning turns up in the English: low for loose translations."""
        en = set(re.findall(r"[a-z]+", p["en"].lower())) | set(words_of(p["en"]))
        ws = [means[w] for w, _ in p["spans"] if means.get(w)]
        return sum(1 for m in ws if m & en) / max(1, len(ws))

    def pick(e):
        mw, best = means[e["key"]], None
        for p, span in by_word.get(e["key"], []):
            n = len(p["spans"])
            if not 3 <= n <= 13 or p["id"] in blocked:
                continue
            if p["id"] not in cards:
                cards[p["id"]] = dict(p, agree=agreement(p)) if presentable(p) else None
            q = cards[p["id"]]
            if not q or q["text"] in used:
                continue
            miss = bool(mw) and not (mw & (set(re.findall(r"[a-z]+", q["en"].lower())) | set(words_of(q["en"]))))
            hard = sum(1 for w, _ in p["spans"] if rank_of.get(base(w), 10**6) > max(2200, e["rank"]))
            score = (6 * miss + 2 * hard + SOURCE_COST[p["src"]] - 2 * (p["id"] in s_audio) - 5 * q["agree"]
                     + 0.4 * abs(n - 6), len(q["text"]), p["id"])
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
            e["sentence_en"], e["credit"], e["sid"] = p["en"], p["credit"], p["id"]
            e["split"] = " ".join(w.replace(UNKNOWN, "?") for w, _ in p["spans"])
            if p["id"] in s_audio:
                e["sent_audio"] = s_audio[p["id"]]
        if w_audio.get(e["word"]):
            e["word_audio"] = w_audio[e["word"]][0]
        e["tags"] = ([e["pos"].replace(" ", "_")] if e["pos"] else []) + [t for t in e.get("tags", []) if t == "meaning_edited"]
    out = finalize(out, cfg["size"])

    # for reviewing the word list, and so that recordings of the deck's words are downloaded first
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    with open(f"{d}/word_forms.tsv", "w", encoding="utf-8") as f:
        f.write("rank\tword\tper million\tsentence\tspellings counted\ttranslated as\tsentence as split\n")
        for e in out:
            top = sorted(e["prof"].items(), key=lambda x: -x[1])[:5]
            f.write(f"{e['rank']}\t{e['word']}\t{e['count']:.0f}\t{e.get('sid', '')}\t" +
                    " ".join(f"{t}:{n}" for t, n in surfaces[e["key"]].most_common(4)) + "\t" +
                    " ".join(w for w, _ in top) + "\t" + e.get("split", "") + "\n")
    with open(f"{d}/not_in_deck.tsv", "w", encoding="utf-8") as f:
        f.write("token\tper million\tkinds of text\n")
        for t, c in raw.most_common(20000):
            if not base(t) and fixed.get(t) not in ("-", "+"):
                f.write(f"{t.replace(UNKNOWN, '?')}\t{c:.0f}\t{sum(1 for s in counts if counts[s][t])}\n")
    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)
    with open(os.path.join(DATA, "wanted", "tha.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(e["word"] for e in out) + "\n")

    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Meanings, parts of speech and romanisation"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("scb-mt-en-th-2020 by VISTEC-depa AI Research Institute of Thailand and Siam Commercial Bank",
         "https://airesearch.in.th/releases/machine-translation-datasets/", "CC BY-SA 4.0",
         "Word frequencies, example sentences and translations"),
        ("Taskmaster-1 by Google, inside scb-mt-en-th-2020", "https://github.com/google-research-datasets/Taskmaster",
         "CC BY 4.0", "English side of the dialogue sentences"),
        ("Mozilla Common Voice, inside scb-mt-en-th-2020", "https://commonvoice.mozilla.org", "CC0",
         "English side of the Common Voice sentences"),
        ("PyThaiNLP word list", "https://github.com/PyThaiNLP/pythainlp", "CC0", "Splitting sentences into words"),
    ]
    people = set()
    for e in out:
        if e.get("sent_audio"):
            people.add((e["sent_audio"]["user"], e["sent_audio"]["licence"], "sentence recordings on Tatoeba"))
        if e.get("word_audio"):
            a = e["word_audio"]
            people.add((a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}"))
    return cfg, out, sources, sorted(people)


GRIM = re.compile(r"\b(rap(e|ed|es|ist)|murder\w*|kill\w*|suicid\w*|behead\w*|genocid\w*|tortur\w*|terroris\w*|massacre\w*|"
                  r"sex\w*|porn\w*|corpses?|slaughter\w*|homosexual\w*|executed|naked|nude|drugs?|rifles?|slaves?)\b", re.I)


STALE = re.compile(r"\b(shall|upon|thou|thee|ye|whilst|hath|quite|gentlem[ae]n|lad(y|ies)|(said|replied|cried|answered|returned|asked) (I|he|she|the|[A-Z]\w+)|"
                   r"(he|she|I|they|\w+) (replied|cried|murmured|exclaimed|remarked|desisted))\b|!|;|--|—|\bone of the (men|two)\b")


def presentable(p):
    """Whether the pair can be printed on a card: whole sentences, no Latin letters, nothing grim."""
    t, en = p["text"], p["en"]
    if re.search(r"[A-Za-z@#\[\]()|/*_\"“”…\\]|\.\.|\d{3}", t) or not en or GRIM.search(en):
        return False
    if any(w[0] == UNKNOWN for w, _ in p["spans"]):  # an unknown stretch is usually a foreign name
        return p["src"] == "tatoeba"
    if p["src"] == "tatoeba":
        return True
    if p["src"] == "voice" and STALE.search(en):     # lines out of old novels, which come out garbled in Thai
        return False
    if not re.search(r"^[A-Z].*[.!?]$", en) or re.search(r"[@#\[\]()|*_\"“”…]|\.\.|[.!?] ", en):
        return False
    return 0.5 <= len(p["spans"]) / len(en.split()) <= 1.9
