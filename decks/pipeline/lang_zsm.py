"""Malay (Malaysian standard): words ranked over Tatoeba, Wiktionary examples, Wikipedia, film subtitles, Amazon MASSIVE requests
and TICO-19; meanings from English Wiktionary (via kaikki.org).

Verb forms with meN- and di- are counted as one word with their base (baca, membaca, dibaca), shown as whichever of baca and
membaca is commoner. Attached -nya, -lah, -kah, -ku, -mu and plain plurals (buku-buku) are counted as the word they belong to.
ber-, ter-, pe- and -an words are words of their own. Where a rule would join the wrong words (mendapat 'get' and dapat 'can'),
overrides/zsm_forms.tsv decides. The reviewed meanings (overrides/zsm.tsv) cover most of the deck and this repo is public, so that
file is not committed."""
import collections, csv, functools, gzip, json, os, re, unicodedata
import brand
from common import OUT, DATA, POOL, EnglishStats, best_meaning, blocked_ids, english_profile, esc, \
    finalize, load_commons_audio, load_overrides, load_tatoeba, load_tatoeba_audio, meaning_words, sentence_ok, word_ok
from lang_wikt import POS_NAMES, SKIP_POS, SKIP_TAGS

CFG = {"code": "zsm", "name": "Malay", "title": brand.deck_title("Malay", "Core 2000"),
       "file": brand.file_name("Malay", "Core 2000"), "template": "Alphabet", "bcp47": "ms", "size": 2000,
       "sentence_note": "each card names the source of its sentence: a Tatoeba number and contributor, a Wiktionary entry, or a "
                        "Wikipedia, TICO-19 or MASSIVE number. Where a source had no close English translation, Cloze Enough wrote one."}
# How much each kind of text counts towards a word's frequency, whatever its size.
WEIGHTS = {"short": 0.32, "subs": 0.28, "wiki": 0.22, "massive": 0.13, "tico": 0.05}
GROUP = {"tatoeba": "short", "wikt": "short"}
SOURCE_COST = {"tatoeba": 0, "wikt": 0, "tico": 3, "massive": 4, "wiki": 4}      # example sentences: everyday Malay first
REGIONS = {"Indonesia", "Brunei", "Riau", "Jakarta", "Javanese", "Medan", "Sabah", "Sarawak", "Pahang", "Penang", "Kelantan",
           "Terengganu", "Thailand", "Netherlands", "Singapore"}
WORD_RE = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
REF = re.compile(r"^(?:[\w,-]+ )*(?:active|passive|form|infinitive|imperative|synonym|spelling|plural) of ([a-z-]+)\b", re.I)
VOWEL = "aeiou"


def norm(s):
    return unicodedata.normalize("NFC", s).lower().replace("’", "'")


def active(b):
    """The meN- forms of a base: baca membaca, tulis menulis, cat mengecat. Loans can keep their first letter (memproses)."""
    c, out = b[0], set()
    if len(re.findall("[aeiou]+", b)) == 1 and len(b) <= 4:
        out.add("menge" + b)
    if c in "lmnrwy":
        out.add("me" + b)
    elif c in "bfv":
        out.add("mem" + b)
    elif c == "p":
        out |= {"mem" + b[1:]} if b[1:2] in VOWEL else {"mem" + b}
        if b.startswith(("per", "pel")):
            out.add("mem" + b)
    elif c in "dcjz":
        out.add("men" + b)
    elif c == "t":
        out |= {"men" + b[1:]} if b[1:2] in VOWEL else {"men" + b}
        if b.startswith("ter"):
            out.add("men" + b)
    elif c == "s":
        out |= {"meny" + b[1:]} if b[1:2] in VOWEL else {"men" + b}
    elif c == "k":
        out |= {"meng" + b[1:]} if b[1:2] in VOWEL else {"meng" + b}
    elif c in "gh" + VOWEL:
        out.add("meng" + b)
    return out


def load_dictionary():
    """entries: {word: [entry]}, links: {word: word it is only a form or spelling of}, examples: [(word, text, English)]"""
    entries, links, examples = collections.defaultdict(list), {}, []
    with gzip.open(os.path.join(DATA, "wiktionary", "zsm.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            w = norm(e.get("word", ""))
            for s in e.get("senses", []):
                for x in s.get("examples", []):
                    en = x.get("english") or x.get("translation")
                    if en and x.get("type") == "example" and not x.get("ref") and "\n" not in x["text"]:
                        examples.append((w, x["text"], en))
            if not WORD_RE.fullmatch(w) or not re.fullmatch("[a-z-]+", w) or e.get("pos") in SKIP_POS or e["word"][:1].isupper() and e["pos"] == "name":
                continue
            good = []
            for s in e.get("senses", []):
                tgt = (s.get("form_of") or s.get("alt_of") or [{}])[0].get("word")
                gl = [g for g in s.get("glosses", []) if g]
                ref = REF.match(gl[-1]) if gl else None
                if tgt or ref:
                    links.setdefault(w, norm(tgt or ref.group(1)))
                    continue
                tags = set(s.get("tags", []))
                if gl and not tags & (SKIP_TAGS | {"uncommon", "poetic", "historical", "morpheme"}) and (not tags & REGIONS or "Malaysia" in tags):
                    good.append(gl[-1])
            if good:
                entries[w].append(dict(e, _glosses=good))
    return entries, {w: b for w, b in links.items() if w not in entries and b != w}, examples


def tsv(name):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", name)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [line.rstrip("\n").split("\t") for line in f if line.strip() and not line.startswith("#")]


def load_sentences(code, examples):
    pairs, all_sents = load_tatoeba(code)
    linked, out = {p["id"]: p for p in pairs}, []
    for i, (text, user) in all_sents.items():
        p = linked.get(i)
        user = "unknown" if user == "\\N" else user
        credit = f"Tatoeba #{i} ({user})" + (f" / #{p['en_id']} ({p['en_user']})" if p else "")
        out.append({"id": i, "src": "tatoeba", "text": text, "en": p["en"] if p else "", "credit": credit})
    count = collections.Counter()
    for w, text, en in examples:
        count[w] += 1
        out.append({"id": f"k-{w}-{count[w]}", "src": "wikt", "text": text, "en": en, "credit": f"Wiktionary: {w}"})
    with open(os.path.join(DATA, "malay", "sentences.tsv"), encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            out.append({"id": r["id"], "src": r["source"], "text": r["text"], "en": r["english"] or "", "credit": r["credit"]})
    english = {r[0]: r[1] for r in tsv("zsm_english.tsv")}      # written by Cloze Enough: closer to the Malay than the source's own
    seen, uniq = set(), []
    for p in out:
        p["text"] = re.sub(r"[\u00ad\u200b-\u200f\ufeff]", "", unicodedata.normalize("NFC", p["text"])).replace("’", "'").strip()
        if p["text"].lower() in seen:
            continue
        seen.add(p["text"].lower())
        p["own"] = p["id"] in english
        p["en"] = english.get(p["id"], p["en"])
        p["spans"] = [(norm(m.group()), m.span()) for m in WORD_RE.finditer(p["text"])]
        uniq.append(p)
    return uniq


def names(sents, min_mid=4, share=0.6):
    """Tokens nearly always capitalised in the middle of a sentence: people and places."""
    mid, cap = collections.Counter(), collections.Counter()
    for p in sents:
        for t, (a, _) in p["spans"][1:]:
            if re.search(r"[.!?:\"']\s*$", p["text"][:a]) or p["src"] == "massive":
                continue
            mid[t] += 1
            cap[t] += p["text"][a].isupper()
    return {t for t, n in mid.items() if n >= min_mid and cap[t] >= share * n}


def make_analyser(known, links, raw):
    @functools.lru_cache(None)
    def base(t, depth=0):
        """The word t is counted as, or None."""
        if t in known:
            return t
        if t in links and depth < 3:
            b = base(links[t], depth + 1)
            if b:
                return b
        if depth > 3 or len(t) < 4:
            return None
        if "-" in t:
            a, b = t.split("-", 1)
            if a == b or re.sub("(nya|ku|mu|lah|kah)$", "", b) == a:
                return base(a, depth + 1)
            if a in ("se", "ke") or b in ("lah", "kah", "nya", "ku", "mu"):
                return base(a if b in ("lah", "kah", "nya", "ku", "mu") else t.replace("-", ""), depth + 1)
            return None
        for end in ("nya", "lah", "kah", "ku", "mu", "tah"):
            if t.endswith(end) and len(t) - len(end) >= 3:
                b = base(t[:-len(end)], depth + 1)
                if b:
                    return b
        for start in ("di", "ku", "kau"):
            if t.startswith(start) and len(t) - len(start) >= 3 and t[len(start):] in verbs:
                return base(t[len(start):], depth + 1)
        return actives.get(t) and base(actives[t], depth + 1)

    verbs = {w for w in known if known[w]} | {w + x for w in known for x in ("kan", "i")}
    actives = {}
    for w in sorted(verbs, key=lambda w: (w not in known, -raw[w], w)):
        for a in active(w) if len(w) > 2 else ():
            actives.setdefault(a, w)
    return base, actives


def tidy_gloss(m, pos, lower):
    """'A bed; The bottom of a river (geology)' -> 'bed; bottom of a river': no notes, capitals or articles, four parts at most."""
    m = re.sub(r"\s*\([^()]*\)", "", m) if re.sub(r"\([^()]*\)|\W", "", m) else m
    m = re.sub(r":\s.*?(?=;|$)|:(?=;|$)", "", m)
    out, n = [], 0
    for sense in m.split(";"):
        parts = []
        for x in sense.strip(" .,").split(", "):
            first = x.split(" ")[0]
            if first[1:].islower() and first.lower() in lower or first in ("A", "To"):
                x = x[0].lower() + x[1:]
            x = re.sub("^(an?|the) (?=[a-z]+( [a-z]+)?$)", "", x) if pos == "noun" else x
            if x and n < 4 and x not in parts and not any(x in o for o in out):
                parts.append(x)
                n += 1
        if parts:
            out.append(parts)
    return "; ".join(", ".join(o) for o in out)


def build():
    if not tsv("zsm.tsv"):
        raise FileNotFoundError("overrides/zsm.tsv is missing. It holds most of the deck's meanings, so it is not in the public repo.")
    code, cfg = "zsm", CFG
    entries, links, examples = load_dictionary()
    fixed = {r[0]: r[1] for r in tsv("zsm_forms.tsv")}
    written = load_overrides(code)
    for w, (mean, pos, _) in written.items():        # words with a hand-written meaning that the dictionary lacks
        if mean != "-" and w not in entries:
            entries[w] = [{"word": w, "_glosses": [mean], "pos": {v: k for k, v in POS_NAMES.items()}.get(pos, pos)}]
            links.pop(w, None)
    sents = load_sentences(code, examples)
    counts = {s: collections.Counter() for s in WEIGHTS}
    for p in sents:
        counts[GROUP.get(p["src"], p["src"])].update(t for t, _ in p["spans"])
    with open(os.path.join(DATA, "malay", "subtitles.txt"), encoding="utf-8") as f:
        for line in f:
            t, n = line.split()
            if re.fullmatch("[a-z-]+", t):
                counts["subs"][t] += int(n)
    capital = names(sents)
    proper = capital - set(written) - set(fixed)
    raw = collections.Counter()                      # occurrences per million words, weighted by source
    for s, c in counts.items():
        n = sum(c.values())
        for t, k in c.items():
            if t not in proper:
                raw[t] += WEIGHTS[s] * k / n * 1e6

    is_verb = {w: any(e.get("pos") == "verb" for e in es) or written.get(w, ("", ""))[1] == "verb" for w, es in entries.items()}
    for t, b in fixed.items():
        if b != t:
            is_verb.pop(t, None)
    base, actives = make_analyser(is_verb, links, raw)
    chosen = {}
    for t in raw:
        k = fixed.get(t) or base(t)
        k = fixed.get(k, k) if k else None
        if k and k != "-":
            chosen[t] = k
    # baca and membaca are one word, shown as the commoner of the two
    group = {}
    for k in set(chosen.values()):
        b = actives.get(k)
        if k not in fixed and b in entries and is_verb.get(b) and is_verb.get(k):
            group[k] = fixed.get(b, b)
    chosen = {t: group.get(k, k) for t, k in chosen.items() if group.get(k, k) in entries}
    shown = {}
    for t, k in chosen.items():
        if actives.get(t) == k and raw[t] > raw[k]:
            shown[k] = t if k not in shown or raw[t] > raw[shown[k]] else shown[k]

    cnt, surfaces, spread = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(set)
    for t, k in chosen.items():
        cnt[k] += raw[t]
        surfaces[k][t] += raw[t]
        spread[k] |= {s for s in counts if counts[s][t]}
    for k in cnt:                                    # a word found in one kind of text only is usually a topic word
        cnt[k] *= {1: 0.3, 2: 0.7}.get(len(spread[k]), 1)
    by_key = collections.defaultdict(list)
    for p in sents:
        p["keys"] = [chosen.get(t, t) for t, _ in p["spans"]]
        for (t, span), k in zip(p["spans"], p["keys"]):
            by_key[k].append((p, span, t))

    stats = EnglishStats([p for p in sents if p["en"]])
    lower = {w for p in sents for w in re.findall(r"(?<=[a-z,] )[a-z]+", p["en"])}       # English words that aren't names
    out, rank_of = [], {}
    for k, c in sorted(cnt.items(), key=lambda x: (-x[1], x[0])):
        word = shown.get(k, k)
        hand = written.get(word) or written.get(k)
        if not word_ok(code, k) or hand and hand[0] == "-":
            continue                                 # meaning '-' in the overrides: not a word to teach
        ents = entries[k]
        if word != k:                                # membaca: the verb senses of baca only
            ents = [e for e in ents if e.get("pos") == "verb"] or ents
        prof = english_profile([p for p, _, _ in by_key[k] if p["en"]], stats)
        mean, idx = best_meaning([e["_glosses"] for e in ents], prof)
        if not mean:
            if not hand:
                continue
            idx = 0
        main = ents[idx]
        said = next((x for x in entries.get(word, []) if x.get("sounds")), None) if word != k else main
        ipa = next((s["ipa"] for s in (said or {}).get("sounds", []) if s.get("ipa", "").startswith("/")), "") if word == k or said else ""
        mean = tidy_gloss(mean, main.get("pos"), lower)
        rank_of[k] = len(out) + 1
        if word in capital and hand:                 # Isnin, Melayu
            word = word.capitalize()
        out.append({"word": word, "reading": ipa, "pos": POS_NAMES.get(main.get("pos"), main.get("pos", "")),
                    "meaning": mean, "rank": len(out) + 1, "key": k, "count": c})
        if hand:                                     # written for the word or for its base, whichever is shown
            out[-1].update(meaning=hand[0], pos=hand[1] or out[-1]["pos"], tags=["meaning_edited"])
        if len(out) >= int(cfg["size"] * POOL):
            break

    # example sentences
    s_audio, w_audio = load_tatoeba_audio(code), load_commons_audio(code)
    cards, blocked, used = {}, blocked_ids(code), set()
    preset = {r[0]: r[1] for r in tsv("zsm_sentences.tsv")}      # word -> sentence id, chosen in review
    reserved = set(preset.values())

    def pick(e):
        mw, best, want = meaning_words(e["meaning"]), None, preset.get(e["word"])
        for p, span, t in by_key.get(e["key"], []):
            n = len(p["spans"])
            if want and p["id"] != want or not want and (p["id"] in reserved or not 3 <= n <= 13) or p["id"] in blocked:
                continue
            if p["id"] not in cards:
                cards[p["id"]] = presentable(p)
            q = cards[p["id"]]
            if not q or q["text"] in used:
                continue
            miss = not (mw & set(re.findall(r"[a-z]+", q["en"].lower()))) if mw else False
            hard = sum(1 for x in p["keys"] if rank_of.get(x, 10**6) > max(2400, e["rank"]))
            form = 0 if t == e["word"].lower() else 1.5 if re.fullmatch(re.escape(e["word"].lower()) + "(nya|lah|kah|ku|mu)", t) else 2.5
            score = (4 * miss + 1.5 * hard + form + SOURCE_COST[p["src"]] - 1.5 * (p["id"] in s_audio) - 2 * p["own"]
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
            if p["own"]:
                e["credit"] += "; English by Cloze Enough"
            if p["id"] in s_audio:
                e["sent_audio"] = s_audio[p["id"]]
        recorded = w_audio.get(e["word"]) or w_audio.get(e["word"].lower())
        if recorded:
            e["word_audio"] = recorded[0]
        e["tags"] = ([e["pos"].replace(" ", "_")] if e["pos"] else []) + [t for t in e.get("tags", []) if t == "meaning_edited"]
        if e["pos"] == "verb":                       # the other common form of the same verb
            other = max((t for t in surfaces[e["key"]] if t != e["word"] and (t == e["key"] or actives.get(t) == e["key"])),
                        key=lambda t: raw[t], default=None)
            if other and raw[other] >= 2:
                e["pos"] = f"verb (also: {other})"
    pool = out
    out = finalize(out, cfg["size"])

    # for reviewing the word list, and so that recordings of the deck's words are downloaded first
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    with open(f"{d}/word_forms.tsv", "w", encoding="utf-8") as f:
        f.write("rank\tword\tper million\tsentence\ttokens counted\n")
        for e in out:
            f.write(f"{e['rank']}\t{e['word']}\t{e['count']:.0f}\t{e.get('sid', '')}\t" +
                    " ".join(f"{t}:{n:.0f}" for t, n in surfaces[e["key"]].most_common(7)) + "\n")
    with open(f"{d}/not_in_deck.tsv", "w", encoding="utf-8") as f:
        f.write("kind\ttoken\tper million\tnote\n")
        for t, c in raw.most_common(9000):
            if t not in chosen and fixed.get(t) != "-":
                f.write(f"unknown\t{t}\t{c:.0f}\t" + " ".join(f"{s}:{counts[s][t]}" for s in counts if counts[s][t]) + "\n")
        for e in pool[:cfg["size"]]:
            if not e.get("cloze"):
                f.write(f"no sentence\t{e['word']}\t{e['count']:.0f}\t{e['meaning']}\n")
        for t in sorted(proper):
            f.write(f"name\t{t}\t0\t\n")
    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)
    with open(os.path.join(DATA, "wanted", "zsm.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(e["word"] for e in out) + "\n")

    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Meanings, parts of speech, IPA, some example sentences and translations"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("Malay and English Wikipedia, collected by OPUS (J. Tiedemann, 2012)", "https://opus.nlpl.eu", "CC BY-SA 4.0",
         "Word frequencies, example sentences and translations"),
        ("MASSIVE 1.1, Amazon.com Inc., built on SLURP", "https://github.com/alexa/massive", "CC BY 4.0",
         "Word frequencies, example sentences and translations; punctuation added"),
        ("TICO-19, Translation Initiative for COVID-19", "https://tico-19.github.io", "CC0",
         "Word frequencies, example sentences and translations"),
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
CAPITALS = re.compile(r"\b(isnin|selasa|rabu|khamis|jumaat|sabtu|ahad|januari|februari|april|mei|jun|julai|ogos|september|oktober|november|disember|"
                      r"krismas|malaysia|inggeris|jepun|cina|(?<=bulan )mac|(?<=\d )mac|"
                      r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?|january|february|june|july|august|october|december|"
                      r"(?<=in )(?:march|may)|(?<=of )(?:march|may)|christmas|english|japanese|chinese)\b", re.I)
EN_QUESTION = re.compile(r"^(what|who|where|when|why|how|which|is|are|do|does|did|can|could|will|would|have|has|should|am)\b", re.I)


def presentable(p):
    """The pair as printed on a card, or None if it can't be one. Spans of the Malay text stay valid."""
    t, en = p["text"].rstrip(), " ".join(p["en"].split())
    if not p["own"]:                                 # a second wording in brackets: "a light (pale) blue shirt"
        en = re.sub(r"\s*\((?!\d)[^()]*\)", "", en).replace("[", "").replace("]", "").strip()
    if not en:
        return None
    if p["src"] in ("massive", "tico") and t[:1].islower():
        if p["src"] == "tico" and not p["own"] and len(t.split()) < 4:
            return None
        q = bool(EN_QUESTION.match(en))
        t, en = (CAPITALS.sub(lambda m: m.group().capitalize(), x) for x in (t, en))
        en = re.sub(r"\bi\b", "I", en).rstrip(".?!")
        t = t.rstrip(".?!")
        return dict(p, text=t[:1].upper() + t[1:] + ("?" if q else "."), en=en[:1].upper() + en[1:] + ("?" if q else "."))
    if p["src"] != "tatoeba" and not (t[:1].isupper() and re.search(r"[^;:,][.?!][\"']?$", t)):
        return None                                  # a phrase, not a sentence
    if not re.search(r"[.?!][\"']?$", t):
        t += en[-1] if en[-1] in ".?!" else ""
    elif re.search(r"\w$", en):
        en += t.rstrip("\"'")[-1]
    if not p["own"] and p["src"] != "tatoeba" and (t.count('"') % 2 or en.count('"') % 2 or ("?" in t) != ("?" in en) or GRIM.search(en)):
        return None
    return dict(p, text=t, en=en)
