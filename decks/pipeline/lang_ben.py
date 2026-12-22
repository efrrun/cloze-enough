"""Bengali: words ranked over Tatoeba, Global Voices news and Amazon MASSIVE requests, meanings from English Wiktionary
(via kaikki.org), audio from Tatoeba and Wikimedia Commons.

Bengali adds articles, plurals, cases and the emphatic -i / -o to the end of a word (বইগুলোতেও 'in the books too'), so
tokens the dictionary lacks are taken apart from the right and counted as their base word. Readings come from
Wiktionary's IPA, written in one romanisation for every card (see roman)."""
import collections, csv, functools, gzip, json, os, re, unicodedata
import brand
from common import OUT, DATA, POOL, EnglishStats, apply_overrides, best_meaning, blocked_ids, english_profile, esc, \
    finalize, gloss_score, load_commons_audio, load_overrides, load_tatoeba, load_tatoeba_audio, meaning_words, \
    sentence_ok, word_ok
from lang_wikt import BAD_FORM_TAGS, FORM_GLOSS, POS_NAMES, SKIP_POS, SKIP_TAGS, WORD_RE, load_form_overrides, norm

CFG = {"code": "ben", "name": "Bengali", "title": brand.deck_title("Bengali", "Core 2000"),
       "file": brand.file_name("Bengali", "Core 2000"), "template": "Indic / Brahmic", "bcp47": "bn", "size": 2000,
       "sentence_note": "each card names the source of its sentence: a Tatoeba number and contributor, the address of a "
                        "Global Voices story, or a MASSIVE number."}
# How much each kind of text counts towards a word's frequency, whatever its size: Global Voices is mostly politics,
# MASSIVE nearly all alarms, e-mail and music.
WEIGHTS = {"tatoeba": 0.55, "gv": 0.27, "massive": 0.18}
SOURCE_COST = {"tatoeba": 0, "massive": 5, "gv": 6}      # example sentences: Tatoeba first

# ------------------------------------------------------------------ romanisation
IPA = [("t͡ʃʰ", "chh"), ("tɕʰ", "chh"), ("t͡ʃ", "ch"), ("tɕ", "ch"), ("d̪͡ʒ", "j"), ("d͡ʒʱ", "jh"), ("dʑʱ", "jh"), ("d͡ʒ", "j"), ("dʑ", "j"),
       ("t̪ʰ", "th"), ("d̪ʱ", "dh"), ("t̪", "t"), ("d̪", "d"), ("ʈʰ", "ṭh"), ("ɖʱ", "ḍh"), ("ʈ", "ṭ"), ("ɖ", "ḍ"),
       ("kʰ", "kh"), ("ɡʱ", "gh"), ("pʰ", "ph"), ("bʱ", "bh"), ("ɽʱ", "ṛh"), ("ɽ", "ṛ"), ("ɡ", "g"), ("ŋ", "ng"),
       ("ʃ", "sh"), ("ʂ", "sh"), ("ɳ", "n"), ("ɕ", "sh"), ("ɾ", "r"), ("ɹ", "r"), ("ɻ", "r"), ("ɦ", "h"), ("ɔ", "ô"), ("æ", "æ"), ("ɛ", "æ"),
       ("ɑ", "a"), ("ä", "a"), ("e̯", "y"), ("i̯", "i"), ("u̯", "u"), ("ʲ", ""), ("v", "bh"), ("f", "ph"), ("ʰ", "h"), ("ʱ", "h")]
LONG = re.compile(r"(chh|ch|jh|j|ṭh|ḍh|ṛh|th|dh|kh|gh|ph|bh|sh|ng|[b-df-hj-np-tv-zṭḍṛ])ː")
VOWEL = "aeiouôæãẽĩõũ"


def roman(ipa, word=""):
    """/kʰao̯a/ khaowa, /ʃɔbd̪o/ shôbdo: ô as in 'saw', æ as in 'cat', a dot for the curled-back ট ড ড়."""
    s = unicodedata.normalize("NFD", ipa.strip("/[] "))
    s = re.sub(r"[ˈˌ.ˑ()\u200b]", "", s)
    s = s.replace("a\u0308", "a").replace("g", "ɡ")
    for a, b in IPA:
        s = s.replace(unicodedata.normalize("NFD", a), b)
    s = re.sub(r"o\u032f(?=[ae])", "ow", s).replace("o\u032f", "o").replace("\u032a", "").replace("\u031f", "").replace("æ\u0303n", "æn").replace("ôow", "ôw")
    s = LONG.sub(lambda m: m.group(1)[0] + m.group(1), s).replace("ː", "")
    s = s.replace("chchh", "cchh").replace("chch", "cch").replace("jjj", "jj").replace("shsh", "ssh").replace("sssh", "ssh")
    s = unicodedata.normalize("NFC", s)
    if "ট" in word and "ত" not in word and "ṭ" not in s:
        s = s.replace("t", "ṭ")
    # the built-in vowel of a last syllable is o: কলম kôlom, উজ্জ্বল ujjol
    m = re.fullmatch(rf"(.*[{VOWEL}].*?)ô([^{VOWEL}]*)", s)
    return m.group(1) + "o" + m.group(2) if m else s


CONS = dict(zip("কখগঘঙচছজঝঞটঠডঢণতথদধনপফবভমযরলশষসহ", "k kh g gh ng ch chh j jh n ṭ ṭh ḍ ḍh n t th d dh n p ph b bh m j r l sh sh sh h".split()))
SIGNS = {"া": "a", "ি": "i", "ী": "i", "ু": "u", "ূ": "u", "ৃ": "ri", "ে": "e", "ৈ": "oi", "ো": "o", "ৌ": "ou"}
VOWELS = {"অ": "ô", "আ": "a", "ই": "i", "ঈ": "i", "উ": "u", "ঊ": "u", "ঋ": "ri", "এ": "e", "ঐ": "oi", "ও": "o", "ঔ": "ou"}


def spell(word):
    """Romanisation from the spelling, for words without IPA. The built-in vowel is ô in the first syllable (o before
    i or u), o later on, and silent at the end except after a cluster."""
    w = norm(word).replace("য\u09bc", "Y").replace("ড\u09bc", "R").replace("ঢ\u09bc", "Q").replace("ক্ষ", "K").replace("জ্ঞ", "G")
    cons = {**CONS, "Y": "y", "R": "ṛ", "Q": "ṛh", "K": "kkh", "G": "gg", "ৎ": "t"}
    units, i = [], 0                                 # [consonants, vowel or None for the built-in one, nasal]
    while i < len(w):
        c = w[i]
        if c in cons:
            cl = [c]
            i += 1
            while i + 1 < len(w) and w[i] == "্" and w[i + 1] in cons:
                cl.append(w[i + 1]); i += 2
            text = cons[cl[0]]
            for n, x in enumerate(cl[1:], 1):
                if x in "যব" and not (x == "ব" and cl[n - 1] in "মব"):   # ya-phala and ba-phala double the consonant inside a word
                    if units:
                        text = text[0] + text
                elif x == "ম" and cl[n - 1] in "তদসশষ" and units:
                    text = text[0] + text
                else:
                    text += cons[x]
            if text.startswith("kkh") and not units:
                text = text[1:]
            if text.startswith("gg") and not units:
                text = text[1:]
            v = None
            if i < len(w) and w[i] in SIGNS:
                v = SIGNS[w[i]]; i += 1
            elif i < len(w) and w[i] == "্":
                v = ""; i += 1
            units.append([text, v, "", len(cl)])
        elif c in VOWELS:
            units.append(["", VOWELS[c], "", 1]); i += 1
        elif c == "ঁ" and units:
            units[-1][2] = "~"; i += 1
        elif c == "ং":
            units.append(["ng", "", "", 1]); i += 1
        else:
            i += 1
    out = ""
    for k, (c, v, nas, size) in enumerate(units):
        if v is None:
            last = k == len(units) - 1
            nxt = next((x for x in units[k + 1:k + 2]), None)
            if last:
                v = "o" if size > 1 or c in ("h", "ṛh") or (units[k - 1][0] == "ng" and units[k - 1][1] == "") else ""
                if k == 0:
                    v = "ô"
            elif k == 0:
                v = "o" if nxt and (nxt[1] or "").startswith(("i", "u")) else "ô"
            else:
                v = "o"
        elif k == 0 and v == "ô" and not c and len(units) > 1 and (units[1][1] or "").startswith(("i", "u")):
            v = "o"
        out += c + (v + "\u0303" if nas and v else v)
    return unicodedata.normalize("NFC", re.sub(r"oa$", "owa", out).replace("aoa", "aowa").replace("eoa", "eowa").replace("ôa", "ôwa"))


def reading(word, entries):
    r = find_reading(word, entries)
    return re.sub("i(?:o|y)?$", "iyo", r) if re.search("[িী]য\u09bc$", word) else r      # জাতীয় jatiyo


def find_reading(word, entries):
    if re.search("(?<!ও)য\u09bc[ািীুূে]", word):        # the IPA leaves out the glide: মেয়ে is meye, not me
        return spell(word)
    for e in entries:
        for s in e.get("sounds", []):
            if s.get("ipa", "").startswith(("/", "[")):
                return roman(s["ipa"], word)
    return spell(word)


# ------------------------------------------------------------------ dictionary
def entry_forms(e):
    """Inflected forms in the entry's tables. Many cells hold extra text: 'বইটি (boiṭa (colloquial), ...)', 'মানুষদের(কে)'."""
    for f in e.get("forms", []):
        tags = set(f.get("tags", []))
        if not tags or tags & (BAD_FORM_TAGS - {"alternative"}) or tags & {"comparative", "superlative"}:
            continue
        w = norm(re.split(r"[\s(,/]", f.get("form", "").strip())[0])
        if w and WORD_RE.fullmatch(w):
            yield w, "alternative" in tags


def load_dictionary():
    """entries: {word: [entry]}; forms: {inflected form or other spelling: {base words}}"""
    entries, forms = collections.defaultdict(list), collections.defaultdict(set)
    with gzip.open(os.path.join(DATA, "wiktionary", "ben.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            w = norm(e.get("word", ""))
            if not w or " " in w or not WORD_RE.fullmatch(w) or e.get("pos") in SKIP_POS:
                continue
            good = []
            for s in e.get("senses", []):
                tgt = (s.get("form_of") or s.get("alt_of") or [{}])[0].get("word")
                gl = [g for g in s.get("glosses", []) if g]
                m = FORM_GLOSS.match(gl[-1]) if gl else None
                if tgt or m:
                    b = norm(tgt or m.group(1)).split(" ")[0]
                    if b != w:
                        forms[w].add(b)
                elif gl and not set(s.get("tags", [])) & SKIP_TAGS and not re.search(r"(?i)chalita|চলিত|সাধু|\bforms? of\b|spelling of", gl[-1]):
                    good.append(gl[-1])
            if good:
                entries[w].append(dict(e, _glosses=good))
            for t, _ in entry_forms(e):
                if t != w:
                    forms[t].add(w)
    return entries, forms


# ------------------------------------------------------------------ verbs
def verb_forms(v):
    """Forms of a verb with a consonant stem (কাটা) or in -ano (দেখানো): Wiktionary has no table for most of them."""
    past = [a + b for a, bs in (("ব", "ো,ে,েন,ি,"), ("ল", "াম,ে,েন,ো,ি,"), ("ত", "াম,ে,েন,ো,ি,"), ("ছ", "ি,ে,েন,ো,িস,িলাম,িল,িলো,িলেন,িলে,"))
            for b in bs.split(",")] + ["তে", "লে"]
    if v.endswith("ানো"):
        base, stem = v[:-2], v[:-3]                  # দেখা-, দেখ-
        out = {base + x for x in past + ["ই", "ও", "য়", "ন", "নোর", "ক"]} | {base + "চ্" + x for x in past if x.startswith("ছ")}
        stems = {stem} | {re.sub("ে(?=[^ািীুূেো]*$)", "ি", stem), re.sub("ো(?=[^ািীুূেো]*$)", "ু", stem)}
        out |= {s + "িয়ে" + x for s in stems for x in ["", *(p for p in past if p.startswith("ছ"))]} | {s + "িও" for s in stems}
    elif v.endswith("া") and len(v) > 2 and not v.endswith(("ওয়া", "োয়া", "্যা")) and v[-2] not in "অআইঈউঊএঐওঔ":
        stem = v[:-1]
        i_u = re.sub("ো(?=[^ািীুূেো]*$)", "ু", re.sub("ে(?=[^ািীুূেো]*$)", "ি", stem))
        a_e = re.sub("া(?=[^ািীুূেো]*$)", "ে", stem)
        out = {stem + x for x in ["ে", "েন", "ো", "িস", "ার", "ি", "ুক", "ায়"]}
        out |= {s + x for s in {stem, i_u} for x in past + ["ি", "ুন", "িস", "ুক"]}
        out |= {s + x for s in {a_e, i_u} for x in ["ে", "ো", *("ে" + p for p in past if p.startswith("ছ"))]}
    else:
        return set()
    return {unicodedata.normalize("NFC", x) for x in out}


# ------------------------------------------------------------------ endings
V = "ািীুূৃেৈোৌ"        # vowel signs
VOWEL_END = V + "অআইঈউঊএঐওঔ"
CASE = ["কে", "র", "ের", "য়ের", "এর", "তে", "ে", "য়", "য়ে", "েতে", "রে", ""]
ARTICLE = ["টা", "টি", "টার", "টির", "টাকে", "টিকে", "টাতে", "টিতে", "টায়", "টুকু", "খানা", "খানি"] + \
          [p + c for p in ("গুলো", "গুলি", "গুলা") for c in ("", "র", "কে", "তে", "য়")]
PEOPLE = ["রা", "েরা", "য়েরা", "দের", "েদের", "য়েদের", "দেরকে", "েদেরকে", "য়েদেরকে", "গণ", "গণের"]
ENDINGS = sorted({unicodedata.normalize("NFC", x) for x in CASE + ARTICLE + PEOPLE if x}, key=lambda x: (len(x), x))   # longest base word first


def loose(t):
    return t.replace("ী", "ি").replace("ূ", "ু").replace("ণ", "ন").replace("ঁ", "")


def build():
    code, cfg = "ben", CFG
    entries, forms = load_dictionary()
    fixed, written = load_form_overrides(code), load_overrides(code)
    for w, (mean, pos, rd) in written.items():       # words with a hand-written meaning that the dictionary lacks
        w = norm(w)
        if mean != "-" and w not in entries:
            entries[w] = [{"word": w, "_glosses": [mean], "pos": pos}]
    causative = {}
    for w, ents in entries.items():
        if any(e.get("pos") == "verb" for e in ents):
            for t in verb_forms(w):
                if t != w:
                    forms[t].add(w)
                    if w.endswith("ানো") and not t.endswith(("ায়", "াতে", "াই", "াবে", "ালে")) and t not in entries:
                        causative[t] = w             # বাড়িয়ে is from বাড়ানো 'to increase', not বাড়া 'to grow'
    pairs, all_sents = load_tatoeba(code)
    for p in pairs:
        p.update(src="tatoeba", credit=f"Tatoeba #{p['id']} ({p['user']}) / #{p['en_id']} ({p['en_user']})")
    more = load_more()

    counts = {s: collections.Counter() for s in WEIGHTS}
    for text, _ in all_sents.values():
        counts["tatoeba"].update(norm(t) for t in WORD_RE.findall(unicodedata.normalize("NFC", text)))
    for p in more:
        counts[p["src"]].update(norm(t) for t in WORD_RE.findall(p["text"]))
    raw = collections.Counter()                      # occurrences per million words, weighted by source
    for s, c in counts.items():
        n = sum(c.values())
        for t, k in c.items():
            raw[t] += WEIGHTS[s] * k / n * 1e6

    by_loose = {}
    for w in sorted(set(entries) | set(forms), key=lambda w: (w not in entries, -raw[w])):
        by_loose.setdefault(loose(w), w)

    def bases(t):
        """Dictionary words t is, or is a listed form of."""
        out = [t] if t in entries else []
        for b in sorted(forms.get(t, ()), key=lambda b: -raw[b]):
            for _ in range(3):
                if b in entries or b not in forms:
                    break
                b = max(forms[b], key=lambda x: raw[x])
            if b in entries:
                out.append(b)
        return out

    def lookup(t):
        for x in (t, *([t[:-1]] if t.endswith("ো") else [t + "ো"] if t[-1:] not in VOWEL_END else []),
                  *([t[:-1] + "ত"] if t.endswith("ৎ") else [])):
            if bases(x):
                return bases(x)
        x = by_loose.get(loose(t)) if len(t) > 3 else None
        return bases(x) if x else []

    def verb(t):
        """Forms the tables lack: করুন (do, polite), করেনি (did not), যাওয়ার (of going) is a noun ending."""
        if t.endswith("ুন") and len(t) > 3:
            for x in (t[:-2] + "েন", t[:-2].replace("ু", "ো") + "েন"):
                if bases(x):
                    return bases(x)
        for no in ("নি", "না"):                      # not, written together: করেনি 'did not', জানিনা 'don't know'
            if t.endswith(no) and len(t) > 3 and any("verb" == e.get("pos") for b in lookup(t[:-2]) for e in entries[b]):
                return lookup(t[:-2])
        return []

    @functools.lru_cache(None)
    def strip(t):
        """Base words after taking off endings: article, plural, case, then the emphatic -i / -o."""
        for clitic in ("", "ই", "ও"):
            x = t[:-1] if clitic and t.endswith(clitic) else t if not clitic else ""
            if len(x) < 2:
                continue
            if clitic:
                b = lookup(x) or verb(x)
                if b:
                    return tuple(b)
            for e in ENDINGS:
                stem = x[:-len(e)]
                if not x.endswith(e) or len(stem) < 2 or stem.endswith("্"):
                    continue
                if e[0] in "রয়" and not e.startswith("রে") and len(e) == 1 and stem[-1] not in VOWEL_END:
                    continue                         # -r only follows a vowel: বাবার, but শহর is not শহ + র
                b = lookup(stem) or (lookup(stem[:-1] + "ৎ") if stem.endswith("ত") else [])
                if b:
                    return tuple(b)
        return ()

    @functools.lru_cache(None)
    def candidates(t):
        if t in causative:
            return (causative[t],)
        out = bases(t) or lookup(t) or verb(t) or list(strip(t))
        if t in entries:
            # করার: the dictionary's 'agreement, promise', but nearly always 'of doing'
            for e in ("র", "ের", "কে", "টা", "টি", "রা", "তে", "ে", "য়"):
                stem = t[:-len(e)]
                if t.endswith(e) and len(stem) > 1 and not stem.endswith("্") and stem in entries and raw[stem] > 1.5 * raw[t]:
                    out = out + [stem]
        return tuple(dict.fromkeys(out))

    # tokens with several readings: decide by how their sentences are translated
    usable = pairs + [p for p in more if p["en"]]
    stats = EnglishStats([p for p in usable if p["src"] != "massive"])
    tok_pairs = collections.defaultdict(list)
    for p in usable:
        p["text"] = unicodedata.normalize("NFC", p["text"])
        p["spans"] = [(norm(m.group()), m.span()) for m in WORD_RE.finditer(p["text"])]
        for t in {t for t, _ in p["spans"]}:
            if len(tok_pairs[t]) < 300:
                tok_pairs[t].append(p)
    chosen, ambiguous = {}, []
    for t in raw:
        if t in fixed:
            if fixed[t] != "-":
                chosen[t] = fixed[t]
            continue
        if len(t) < 2 and t not in entries:
            continue
        c = candidates(t)
        if len(c) > 1:
            prof = english_profile(tok_pairs[t], stats)
            score = {k: max((gloss_score(g, prof) for e in entries[k] for g in e["_glosses"]), default=0)
                     + 0.05 * (k == t) - 0.02 * i for i, k in enumerate(c)}
            c = sorted(c, key=lambda k: -score[k])
            ambiguous.append((raw[t], t, c[0], score))
        if c:
            chosen[t] = c[0]
    for t, k in list(chosen.items()):                # whole entries merged or dropped by hand
        k = fixed.get(k, k)
        if k == "-" or k not in entries:
            del chosen[t]
        else:
            chosen[t] = k

    cnt, surfaces, spread = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(set)
    for t, k in chosen.items():
        cnt[k] += raw[t]
        surfaces[k][t] += round(raw[t])
        spread[k] |= {s for s in counts if counts[s][t]}
    for k in cnt:                                    # a word found in one kind of text only is usually a topic word
        cnt[k] *= {1: 0.4, 2: 0.8}.get(len(spread[k]), 1)
    by_key = collections.defaultdict(list)
    for p in usable:
        p["keys"] = [chosen.get(t, t) for t, _ in p["spans"]]
        for (_, span), k in zip(p["spans"], p["keys"]):
            by_key[k].append((p, span))

    out, rank_of = [], {}
    for k, c in cnt.most_common():
        if not word_ok(code, k) or written.get(k, ("",))[0] == "-":
            continue                                 # meaning '-' in the overrides: not a word to teach
        ents = entries[k]
        prof = english_profile([p for p, _ in by_key[k]], stats)
        mean, idx = best_meaning([e["_glosses"] for e in ents], prof)
        if not mean:
            continue
        main = ents[idx]
        rank_of[k] = len(out) + 1
        out.append({"word": unicodedata.normalize("NFC", main["word"]), "reading": reading(k, [main] + ents),
                    "pos": POS_NAMES.get(main.get("pos"), main.get("pos", "")), "meaning": mean, "rank": len(out) + 1, "key": k, "count": c})
        if len(out) >= int(cfg["size"] * POOL):
            break
    apply_overrides(code, out)

    # example sentences
    s_audio, w_audio = load_tatoeba_audio(code), load_commons_audio(code)
    cards, blocked, used = {}, blocked_ids(code), set()

    def pick(e):
        mw, best = meaning_words(e["meaning"]), None
        for p, span in by_key.get(e["key"], []):
            n = len(p["spans"])
            if not 2 <= n <= 13 or p["id"] in blocked:
                continue
            if p["id"] not in cards:
                cards[p["id"]] = presentable(p)
            q = cards[p["id"]]
            if not q or q["text"] in used:
                continue
            miss = bool(mw) and not (mw & set(re.findall(r"[a-z]+", q["en"].lower())))
            hard = sum(1 for x in p["keys"] if rank_of.get(x, 10**6) > max(2400, e["rank"]))
            score = (6 * miss + 2 * hard + SOURCE_COST[p["src"]] - 2 * (p["id"] in s_audio)
                     + 0.5 * abs(n - 6), len(q["text"]), p["id"])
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
            if p["id"] in s_audio:
                e["sent_audio"] = s_audio[p["id"]]
        wa = w_audio.get(e["word"]) or w_audio.get(e["key"])
        if wa:
            e["word_audio"] = wa[0]
        e["tags"] = ([e["pos"].replace(" ", "_")] if e["pos"] else []) + [t for t in e.get("tags", []) if t == "meaning_edited"]
    out = finalize(out, cfg["size"])

    # for reviewing the word list, and so that recordings of the deck's words are downloaded first
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    with open(f"{d}/word_forms.tsv", "w", encoding="utf-8") as f:
        f.write("rank\tword\tper million\tsentence\ttokens counted\n")
        for e in out:
            f.write(f"{e['rank']}\t{e['word']}\t{e['count']:.0f}\t{e.get('sid', '')}\t" +
                    " ".join(f"{t}:{n}" for t, n in surfaces[e["key"]].most_common(6)) + "\n")
    with open(f"{d}/not_in_deck.tsv", "w", encoding="utf-8") as f:
        f.write("kind\ttoken\tper million\tnote\n")
        for t, c in raw.most_common(9000):
            if t not in chosen and fixed.get(t) != "-":
                f.write(f"unknown\t{t}\t{c:.0f}\t{sum(1 for s in counts if counts[s][t])} sources\n")
        for c, t, best, score in sorted(ambiguous, reverse=True)[:1500]:
            f.write(f"ambiguous\t{t}\t{c:.0f}\t{best} <- " + " ".join(f"{k}:{v:.2f}" for k, v in score.items()) + "\n")
    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)
    with open(os.path.join(DATA, "wanted", "ben.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(e["word"] for e in out) + "\n")

    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Meanings, parts of speech and pronunciations (IPA, rewritten as romanisation)"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("Global Voices, collected by CASMACAT and OPUS (J. Tiedemann, 2012)", "https://globalvoices.org", "CC BY 3.0",
         "Word frequencies, example sentences and translations"),
        ("MASSIVE 1.1, Amazon.com Inc., built on SLURP", "https://github.com/alexa/massive", "CC BY 4.0",
         "Word frequencies, example sentences and translations; punctuation added"),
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
def load_more():
    with open(os.path.join(DATA, "bengali", "sentences.tsv"), encoding="utf-8") as f:
        return [{"id": r["id"], "src": r["source"], "text": r["text"], "en": r["english"] or "", "credit": r["credit"]}
                for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)]


GRIM = re.compile(r"\b(rap(e|ed|es|ist)|murder\w*|kill\w*|suicid\w*|behead\w*|genocid\w*|tortur\w*|terroris\w*|massacre\w*|"
                  r"sex\w*|porn\w*|corpses?|dead bod\w+|slaughter\w*|gay|homosexual\w*|executed)\b", re.I)
EN_QUESTION = re.compile(r"^(what|who|where|when|why|how|which|is|are|do|does|did|can|could|will|would|have|has|should|am)\b", re.I)
QUESTION = re.compile(r"(?<!\S)(কি|কী|কে|কার|কোথায়|কখন|কেন|কেমন|কত|কতটা|কবে|কোন|কয়টা|কয়টি|কতগুলি|কতক্ষণ)(?!\S)")


def presentable(p):
    """The pair as printed on a card, or None if it can't be one. The Bengali text keeps its length, so spans stay valid."""
    t, en = p["text"].rstrip(), " ".join(p["en"].split())
    if not en or re.search(r"[A-Za-z]", t):
        return None
    if p["src"] == "massive":
        if bool(QUESTION.search(unicodedata.normalize("NFC", t))) != bool(EN_QUESTION.match(en)):
            return None
        q = bool(EN_QUESTION.match(en))
        en = re.sub(r"\bi\b", "I", en)
        return dict(p, text=t + ("?" if q else "।"), en=en[:1].upper() + en[1:] + ("?" if q else "."))
    t = re.sub(r"\s*[|।.]$", "।", t)
    if p["src"] == "gv":
        if not re.search(r"[।?!]$", t) or re.search(r"[@#\[\]()|/:*_…\"'“”‘’]|\.\.|http|[০-৯\d]{3}|[।?!].*[।?!]", t):
            return None
        if re.search(r"[@#\[\]()|*_:…\"“”]|http|\.\.", en) or not re.search(r"^[A-Z].*[.!?]$", en) or re.search(r"[.!?] ", en):
            return None
        if ("?" in t) != ("?" in en) or GRIM.search(en):
            return None
        a, b = len(p["spans"]), len(en.split())
        if not 0.5 <= a / max(b, 1) <= 1.15:         # far-off lengths are loose or misaligned translations
            return None
    return dict(p, text=t, en=en)
