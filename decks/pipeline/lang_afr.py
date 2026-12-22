"""Afrikaans: core vocabulary ranked by frequency in several kinds of open text, because Tatoeba has only about 5,000
Afrikaans sentences (see scripts/fetch_afr.py). Meanings and IPA from English Wiktionary; example sentences from Tatoeba
first, then African Storybook, SMOL, Wikipedia translations, MASSIVE and NTREX-128; recordings from Wikimedia Commons.
The reviewed meanings (overrides/afr.tsv) cover most of the deck and this repo is public, so that file is not committed."""
import collections, csv, functools, os, re, unicodedata
import brand
from common import (DATA, OUT, POOL, EnglishStats, apply_overrides, best_meaning, blocked_ids, english_profile, esc, finalize,
                    gloss_score, load_commons_audio, load_overrides, load_tatoeba, load_tatoeba_audio, meaning_words,
                    sentence_ok, word_ok)
from lang_wikt import POS_NAMES, load_form_overrides, load_wikt, proper_nouns

CFG = {"code": "afr", "name": "Afrikaans", "title": brand.deck_title("Afrikaans", "Core 2000"),
       "file": brand.file_name("Afrikaans", "Core 2000"), "template": "Alphabet", "bcp47": "af", "size": 2000,
       "sentence_note": "each card names the source of its sentence."}
WEIGHTS = {"tatoeba": 0.30, "subtitles": 0.28, "cv": 0.13, "asp": 0.10, "smol": 0.05, "wiki": 0.06, "massive": 0.05, "ntrex": 0.03}
SOURCE_COST = {"tatoeba": 0, "cv": 1, "asp": 2, "smol": 2, "wiki": 5, "massive": 5, "ntrex": 7}      # example sentences: Tatoeba first
WORD_RE = re.compile(r"(?<![\w'])'n(?!\w)|[^\W\d_]+(?:[-'][^\W\d_]+)*", re.U)
VOWELS = "aeiouyêëéèôöóûüîïá"


def norm(t):
    return unicodedata.normalize("NFC", t).lower()


def tidy_text(t):
    """One spelling of the article: 'n, also when typed as ŉ, ’n or `n."""
    t = unicodedata.normalize("NFC", t).replace("ŉ", "'n").translate(str.maketrans("’‘`´", "''''"))
    t = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", t)
    t = re.sub(r" +(?=[.,?!;:](\s|$))", "", " ".join(t.split()))
    return re.sub(r"(?<!\S)' ?[nN](?=\s)", "'n", t).strip()


def stems(t):
    """Words t may be an ending added to: katte > kat, skole > skool, oë > oog, briewe > brief, boompie > boom."""
    if len(t) < 3:
        return []
    out = []

    def bare(x):
        """The word as it is spelled without the ending -e / -er."""
        if len(x) < 2:
            return []
        r = [x]
        if x[-1] == x[-2] and x[-1] not in VOWELS:
            r.append(x[:-1])                                  # katt- > kat
        if len(x) > 2 and x[-1] not in VOWELS and x[-2] in "aeou" and (x[-3] not in VOWELS or x[-3] in "iu"):
            r.append(x[:-1] + x[-2:][0] + x[-1])              # skol- > skool
        if x[-1] == "w":
            r += [y[:-1] + "f" for y in list(r)]              # briew- > brief
        return r

    if t.endswith("ë"):
        r = t[:-1]
        out += [r + "g", r + "eg"] + ([r + r[-1] + "g"] if r[-1:] in "aeou" else [])          # oë > oog, hoë > hoog
    if t.endswith("ae"):
        out += [t[:-1] + "ag", t[:-1] + "g"]                  # vrae > vraag, dae > dag
    for e in ("ste", "ere", "er", "e"):
        if t.endswith(e):
            out += bare(t[:-len(e)])
    if t.endswith("te"):
        out += [t[:-1], t[:-2]]                               # agste > agst, aspekte > aspek
    if t.endswith("hede"):
        out.append(t[:-4] + "heid")                           # geleenthede > geleentheid
    if t.endswith("iële"):
        out.append(t[:-4] + "ieel")                           # finansiële > finansieel
    for e in ("'s", "s", "ens", "ers"):
        if t.endswith(e):
            out.append(t[:-len(e)])
    for e in ("etjie", "tjie", "jie", "pie", "kie", "ie"):
        for x in (t, t[:-1] if t.endswith("s") else ""):
            if x.endswith(e) and len(x) - len(e) > 1:
                out += bare(x[:-len(e)]) if e in ("etjie", "ie") else [x[:-len(e)]]
    return [x for x in dict.fromkeys(out) if len(x) > 1 and x != t]


def load_more():
    with open(os.path.join(DATA, "afrikaans", "sentences.tsv"), encoding="utf-8") as f:
        return [{"id": r["id"], "src": r["source"], "text": tidy_text(r["text"]), "en": r["english"] or "", "credit": r["credit"]}
                for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)]


def load_english():
    """overrides/afr_english.tsv: sentence id, English written by Cloze Enough where the source has none or a loose one,
    and optionally the Afrikaans with its spelling corrected."""
    path, out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", "afr_english.tsv"), {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if len(p) >= 2 and not line.startswith("#"):
                    out[p[0]] = (p[1], p[2] if len(p) > 2 else "")
    return out


def load_chosen():
    """overrides/afr_sentences.tsv: word, id of the example sentence to use where the automatic choice was weak."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", "afr_sentences.tsv")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return dict(line.rstrip("\n").split("\t")[:2] for line in f if "\t" in line and not line.startswith("#"))


def tidy_gloss(m):
    """Dictionary definitions as short glosses: 'A house, residence' > 'house, residence'."""
    m = re.sub(r"(^|; )(?:An?|The) (?=[a-z(])", r"\1", m)
    return re.sub(r"(^|; )(To|Vegetables)\b", lambda x: x.group().lower(), m)


GRIM = re.compile(r"\b(rap(e|ed|es|ist)|murder\w*|kill\w*|suicid\w*|genocid\w*|tortur\w*|terroris\w*|massacre\w*|sex\w*|porn\w*|"
                  r"corpses?|slaughter\w*|executed|slaves?)\b", re.I)
DAYS = {w.lower(): w for w in ("Maandag Dinsdag Woensdag Donderdag Vrydag Saterdag Sondag Januarie Februarie Maart April Mei Junie Julie "
                               "Augustus September Oktober November Desember Kersfees Kersdag Afrikaans Engels "
                               "Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February March May June July "
                               "August October December Christmas English Saterdae Sondae Saturdays Sundays Mondays Fridays").split()}
EN_QUESTION = re.compile(r"^(what|who|where|when|why|how|which|is|are|do|does|did|can|could|will|would|have|has|should|am)\b(?! not\b)", re.I)


def presentable(p, en_words):
    """The pair as printed on a card, or None if it can't be one. Only the end of the text and its capitals change."""
    t, en = p["text"], " ".join(p["en"].split())
    if not en or GRIM.search(en):
        return None
    if p["src"] == "massive":                                 # stored in lower case without punctuation
        if any(w not in DAYS and w not in en_words for w in re.findall(r"[a-z]+", en)):
            return None                                       # names, in the source often changed to other ones in translation
        q = bool(EN_QUESTION.match(en))
        en = re.sub(r"\bi\b", "I", en)
        t, en = (re.sub(r"[^\W\d_]+", lambda m: DAYS.get(m.group(), m.group()), x) for x in (t, en))
        t = t[:3] + t[3:4].upper() + t[4:] if t.startswith("'n ") else t[:1].upper() + t[1:]
        return dict(p, text=t + ("?" if q else "."), en=en[:1].upper() + en[1:] + ("?" if q else "."))
    if p["src"] != "tatoeba" and not p.get("ours"):
        if not re.search(r"[.?!]$", t) or not re.search(r"^[A-Z].*[.!?]$", en) or ("?" in t) != ("?" in en):
            return None
        if re.search(r"[@#\[\]()|/*_…\"“”„]|\.\.|\d{3}|[.?!] ", t[:-1] + " " + en[:-1]):
            return None
        if not 0.6 <= len(p["spans"]) / max(len(en.split()), 1) <= 1.6:          # loose or misaligned translation
            return None
    return dict(p, text=t, en=en)


def build():
    code, cfg = "afr", CFG
    if not load_overrides(code):
        raise FileNotFoundError("overrides/afr.tsv is missing. It holds most of the deck's meanings, so it is not in the public repo.")
    entries, form2lemma = load_wikt(code)
    written, fixed = load_overrides(code), load_form_overrides(code)
    for w, (meaning, pos, reading) in written.items():        # common words the dictionary lacks
        if norm(w) not in entries and meaning != "-":
            entries[norm(w)].append({"word": w, "pos": pos, "_glosses": [meaning],
                                     "sounds": [{"ipa": reading}] if reading else []})
    english, wanted_sentence = load_english(), load_chosen()
    pairs, all_sents = load_tatoeba(code)
    pairs = [{**p, "src": "tatoeba", "text": tidy_text(p["text"]),
              "credit": f"Tatoeba #{p['id']} ({p['user']}) / #{p['en_id']} ({p['en_user']})"} for p in pairs]
    have = {p["id"] for p in pairs}
    pairs += [{"id": i, "src": "tatoeba", "text": tidy_text(all_sents[i][0]), "en": "", "credit": f"Tatoeba #{i} ({all_sents[i][1]})"}
              for i in english if i in all_sents and i not in have]
    more = load_more()
    for p in pairs + more:
        if p["id"] in english:
            had, (p["en"], text) = p["en"], english[p["id"]]
            p["text"], p["ours"] = text or p["text"], True
            p["credit"] += "; " + ("text edited, " if text else "") + ("English edited by" if had else "English by") + " Cloze Enough"

    counts = {s: collections.Counter() for s in WEIGHTS}
    for text, _ in all_sents.values():
        counts["tatoeba"].update(norm(t) for t in WORD_RE.findall(tidy_text(text)))
    for p in more:
        counts[p["src"]].update(norm(t) for t in WORD_RE.findall(p["text"]))
    with open(os.path.join(DATA, "afrikaans", "subtitles.txt"), encoding="utf-8") as f:
        for line in f:
            t, n = line.rsplit(" ", 1)
            counts["subtitles"][{"n": "'n"}.get(t, norm(t))] += int(n)
    raw = collections.Counter()                      # occurrences per million words, weighted by source
    for s, c in counts.items():
        n = sum(c.values())
        for t, k in c.items():
            raw[t] += WEIGHTS[s] * k / n * 1e6

    cased = {p["id"]: (p["text"], "") for p in more if p["src"] != "massive"}
    names = proper_nouns({**{k: (tidy_text(t), u) for k, (t, u) in all_sents.items()}, **cased}) \
        - {norm(w) for w in written} - {t for t, b in fixed.items() if b != "-"}

    seen = [collections.Counter(w for p in pairs + more if p["src"] != "massive" for w in re.findall(rx, p["en"][1:]))
            for rx in (r"(?<![\w'])[a-z]+", r"(?<![\w'])[A-Z][a-z]+")]
    en_words = {w for w, n in seen[0].items() if n > seen[1][w.capitalize()] and (len(w) > 1 or w == "a")} | {"i", "s", "t", "m", "don"}

    @functools.lru_cache(None)
    def bases(t):
        out = [t] if t in entries else []
        b = form2lemma.get(t)
        for _ in range(3):
            if b in entries or b not in form2lemma:
                break
            b = form2lemma[b]
        return tuple(dict.fromkeys(out + ([b] if b in entries else [])))

    def is_verb(w):
        return any(e.get("pos") == "verb" for e in entries.get(w, [])) or re.search(r"(?:^|; )to [a-z]", written.get(w, ("",))[0])

    @functools.lru_cache(None)
    def candidates(t):
        out = list(bases(t))
        if out:
            return tuple(out)
        m = re.match(r"^(.*?)ge(.+)$", t)                     # gewerk > werk, opgetel > optel
        if m:
            for x in (m.group(1) + m.group(2), m.group(1) + m.group(2).replace("ï", "i", 1).replace("ë", "e", 1)):
                if is_verb(x):
                    return (x,)
        found = [b for x in stems(t) for b in bases(x)]
        return tuple(sorted(set(found), key=lambda b: -raw[b])[:1])

    # tokens with several readings: decide by how their sentences are translated
    usable = pairs + [p for p in more if p["en"]]
    stats = EnglishStats([p for p in usable if p["src"] != "massive"])
    tok_pairs = collections.defaultdict(list)
    for p in usable:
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
        if t in names:
            continue
        c = candidates(t)
        if len(c) > 1:
            prof = english_profile(tok_pairs[t], stats)
            score = {k: max((gloss_score(g, prof) for e in entries[k] for g in e["_glosses"]), default=0)
                     + 0.05 * (k == t) for k in c}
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
        surfaces[k][t] += raw[t]
        spread[k] |= {s for s in counts if counts[s][t]}
    for k in cnt:                                    # a word found in one kind of text only is usually a topic word
        cnt[k] *= {1: 0.4, 2: 0.7}.get(len(spread[k]), 1)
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
        mean, idx = best_meaning([e["_glosses"] for e in ents], english_profile([p for p, _ in by_key[k]], stats))
        if not mean and k not in written:
            continue
        main = ents[max(idx, 0)]
        ipa = next((s["ipa"] for e in [main] + ents for s in e.get("sounds", []) if s.get("ipa")), "")
        rank_of[k] = len(out) + 1
        out.append({"word": tidy_text(main["word"]), "reading": ipa.split(" ~ ")[0].split(",")[0].strip(),
                    "pos": POS_NAMES.get(main.get("pos"), main.get("pos", "")), "meaning": tidy_gloss(mean),
                    "rank": len(out) + 1, "key": k, "count": c})
        if len(out) >= int(cfg["size"] * POOL):
            break
    apply_overrides(code, out)

    # example sentences
    s_audio, w_audio = load_tatoeba_audio(code), load_commons_audio(code)
    cards, blocked, used = {}, blocked_ids(code), set()

    def pick(e):
        mw, best, rare = meaning_words(e["meaning"]), None, max(2400, e["rank"])
        for p, span in by_key.get(e["key"], []):
            n = len(p["spans"])
            asked = wanted_sentence.get(e["word"]) == p["id"]
            if not asked and (not 3 <= n <= 14 or p["id"] in blocked):
                continue
            if p["id"] not in cards:
                cards[p["id"]] = presentable(p, en_words)
            q = cards[p["id"]]
            if not q or (q["text"] in used and not asked):
                continue
            miss = bool(mw) and not (mw & set(re.findall(r"[a-z]+", q["en"].lower())))
            hard = sum(1 for x in p["keys"] if rank_of.get(x, 10**6) > rare)
            score = (-100 * asked + 8 * miss + 2 * hard + SOURCE_COST[p["src"]] - 2 * (p["id"] in s_audio) + 0.5 * abs(n - 7),
                     len(q["text"]), p["id"])
            if (best is None or score < best[0]) and sentence_ok(code, q):
                best = (score, q, span)
        return best

    for e in sorted(out, key=lambda e: len(by_key.get(e["key"], []))):      # words with few sentences choose first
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
        wa = w_audio.get(e["word"]) or w_audio.get(e["key"]) or w_audio.get(e["word"].capitalize())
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
                    " ".join(f"{t}:{n:.0f}" for t, n in surfaces[e["key"]].most_common(6)) + "\n")
    with open(f"{d}/not_in_deck.tsv", "w", encoding="utf-8") as f:
        f.write("kind\ttoken\tper million\tnote\n")
        for t, c in raw.most_common(9000):
            if t not in chosen and fixed.get(t) != "-":
                f.write(f"{'name' if t in names else 'unknown'}\t{t}\t{c:.0f}\t{sum(1 for s in counts if counts[s][t])} sources\n")
        for c, t, best, score in sorted(ambiguous, reverse=True)[:1500]:
            f.write(f"ambiguous\t{t}\t{c:.0f}\t{best} <- " + " ".join(f"{k}:{v:.2f}" for k, v in score.items()) + "\n")
    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)
    with open(os.path.join(DATA, "wanted", "afr.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(e["word"] for e in out if " " not in e["word"]) + "\n")

    everything = "Word frequencies, example sentences and translations"
    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Meanings, parts of speech and IPA"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", everything),
        ("African Storybook, collected by the Global African Storybook Project", "https://www.africanstorybook.org", "CC BY 4.0", everything),
        ("SMOL by Google", "https://huggingface.co/datasets/google/smol", "CC BY 4.0", everything),
        ("Wikipedia translations, collected by OPUS (J. Tiedemann, 2012)", "https://af.wikipedia.org", "CC BY-SA 4.0", everything),
        ("MASSIVE 1.1, Amazon.com Inc., built on SLURP", "https://github.com/alexa/massive", "CC BY 4.0",
         everything + "; capitals and punctuation added"),
        ("NTREX-128 by Microsoft", "https://github.com/MicrosoftTranslator/NTREX", "CC BY-SA 4.0", everything),
        ("Mozilla Common Voice, Afrikaans sentence collection", "https://github.com/common-voice/common-voice", "CC0 1.0",
         "Word frequencies and example sentences, translated by Cloze Enough"),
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
