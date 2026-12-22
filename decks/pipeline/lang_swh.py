"""Swahili: words ranked over four kinds of text (Tatoeba, African Storybook stories, Global Voices news, Amazon MASSIVE
requests), meanings from English Wiktionary (via kaikki.org), audio from Wikimedia Commons.

Swahili builds its verbs by prefixing (ni-na-ku-penda 'I love you'), so tokens are taken apart with a small verb
analyser and counted as their stem. Verbs, adjectives and possessives are dictionary stems, and are shown the way
dictionaries print them: -penda, -zuri, -angu. Verbs of one syllable also show the infinitive, whose ku- they keep
in most tenses: -la (kula)."""
import collections, csv, functools, gzip, json, os, re
import brand
from common import OUT, DATA, POOL, EnglishStats, apply_overrides, best_meaning, english_profile, esc, finalize, \
    gloss_score, load_commons_audio, load_overrides, load_tatoeba, load_tatoeba_audio, meaning_words, sentence_ok, \
    blocked_ids, word_ok
from lang_wikt import POS_NAMES, SKIP_TAGS, WORD_RE, find_span, load_form_overrides, norm, proper_nouns

CFG = {"code": "swh", "name": "Swahili", "title": brand.deck_title("Swahili", "Core 2000"),
       "file": brand.file_name("Swahili", "Core 2000"), "template": "Alphabet", "bcp47": "sw", "size": 2000,
       "sentence_note": "each card names the source of its sentence: a Tatoeba number and contributor, an African "
                        "Storybook story with its author and translator, the address of a Global Voices story, or a MASSIVE number."}
# How much each kind of text counts towards a word's frequency, whatever its size: MASSIVE is nearly all alarms,
# e-mail and music, and Global Voices is mostly politics.
WEIGHTS = {"tatoeba": 0.35, "asp": 0.30, "gv": 0.25, "massive": 0.10}
# Example sentences: stories and Tatoeba first, news next, MASSIVE (typed without capitals or punctuation) last.
SOURCE_COST = {"asp": 0, "tatoeba": 1, "gv": 3, "massive": 6}

# ------------------------------------------------------------------ verb analyser
SUBJECT = "ni n u w a tu tw m mw wa i y li l ya ki ch vi vy zi z ku kw pa mu".split()
NEGATIVE = "si hu ha hatu ham hamu hawa hai hali haya haki havi hazi haku hapa".split()
RELATIVE = "ye o yo lo cho vyo zo ko po mo".split()
OBJECT = ["", "ni", "ku", "kw", "m", "mw", "mu", "tu", "wa", "u", "i", "li", "ya", "ki", "vi", "zi", "pa", "ji"]
KEEPS_KU = {"la", "nywa", "ja", "fa", "wa", "nya", "cha", "chwa", "enda", "isha"}      # anakula, amekwenda


def _prefixes():
    """{prefix: (final vowels allowed, whether -ku- of short verbs may follow)}"""
    p = {}
    add = lambda s, finals, ku: p.setdefault(s, set()).add((finals, ku))
    for s in SUBJECT:
        for t in ("na", "li", "ta", "me", "mesha", "sha", "nge", "ngali", "ngeli", "singe", "singali", "ki", "ka", "kisha", "japo"):
            add(s + t, "a", t not in ("ki", "ka", "kisha"))      # akila, akaenda: no -ku-
            for r in RELATIVE if t in ("na", "li") else ():
                add(s + t + r, "a", True)
        for r in RELATIVE:
            add(s + "taka" + r, "a", True)
            add(s + "si" + r, "a", True)
        add(s, "e", False)                          # subjunctive: asome
        add(s + "si", "e", False)                   # usisome
        add(s + "ka", "e", False)
        add(s, "rel", False)                        # asomaye, wafanyavyo
    for s in ("na", "wa", "twa", "mwa", "ya", "la", "cha", "vya", "za", "kwa", "a"):
        add(s, "a", False)                          # napenda, waona
    for s in NEGATIVE:
        add(s, "i", False)                          # sipendi
        for t in ("ku", "ta", "ja", "nge", "ngali", "kw"):
            add(s + t, "a", t not in ("ku", "kw", "ja"))      # hakula, hajala
    for s in ("ku", "kw", "kuto", "kutoku", "hu", "nika", "ka", "ki", "naku"):
        add(s, "a", s == "kuto")
    add("", "a", False)                             # soma!
    add("", "e", False)                             # msome!, someni!
    return p


PREFIXES = _prefixes()


def passive_owner(v, verbs):
    """-tolewa is far more often the passive of -toa 'give out' than of -tolea 'give out for'; so too -pokelewa, -chukuliwa."""
    if v.endswith(("lea", "lia")) and v not in ("achilia", "shambulia", "simulia") and verbs.get(v[:-3] + "a"):
        return v[:-3] + "a"
    return v


def stem_table(verbs):
    """verbs: {verb: whether the dictionary gives it a meaning}, passives only for those. {surface stem: {(lemma, final)}} for every final vowel and the regular passive."""
    t = collections.defaultdict(set)
    verbs = {**verbs, "elea": False} if "elea" in verbs else verbs     # -elewa 'understand' is not the passive of -elea 'float'
    for v in verbs:
        owner = passive_owner(v, verbs)
        if v.endswith("a"):
            r = v[:-1]
            for f in "aei":
                t[r + f].add((v, f))
                if verbs[v] and len(r) > 1 and not r.endswith("w"):
                    t[r + "w" + f].add((owner, f))
        else:                                       # borrowed verbs keep their last vowel: -fikiri, -jibu, -samehe
            for f in "aei":
                t[v].add((v, f))
                if verbs[v]:
                    t[(v[:-1] + "i" if v.endswith("u") else v) + "w" + f].add((v, f))
    return t


def analyse(token, stems):
    """Verb lemmas the token can be a form of, the likeliest first (fewest pieces, longest stem)."""
    out = {}
    for i in range(0, len(token)):
        for finals, ku in PREFIXES.get(token[:i], ()):
            rest = token[i:]
            for o in OBJECT:
                if not rest.startswith(o):
                    continue
                if o and i == 0 and finals == "a":
                    continue                        # an object marker needs something in front, or ends in -e
                body = rest[len(o):]
                tails = [(body, "")]
                if finals == "rel":
                    tails = [(body[:-len(r)], "a") for r in RELATIVE if body.endswith(r)]
                elif body.endswith("ni") and (i == 0 or o):
                    tails.append((body[:-2], ""))    # someni!, nawaambieni
                elif body.endswith("je"):
                    tails.append((body[:-2], ""))    # unawezaje?
                for b, _ in tails:
                    for lemma, final in stems.get(b, ()):
                        want = "a" if finals == "rel" else finals
                        if final != want:
                            continue
                        if lemma in KEEPS_KU - {"enda"} and want == "a" and o == "" and ku:
                            continue                # anala is not a word: anakula
                        cost = (bool(o) + (i > 0) * 0.1 + 2 * (len(lemma) < 3), -len(b))
                        if lemma not in out or cost < out[lemma]:
                            out[lemma] = cost
                if ku and o in ("ku", "kw"):        # the ku- of short verbs: ana-ku-la, ame-kw-enda
                    for lemma, final in stems.get(body, ()):
                        if lemma in KEEPS_KU and final == "a":
                            out[lemma] = min(out.get(lemma, (9, 0)), (0.2, -len(body)))
    return sorted(out, key=lambda v: (out[v], -len(v), v))          # ties: -ambiwa before -ambia, the same in every run


# ------------------------------------------------------------------ dictionary
# Passives with a meaning of their own; every other passive counts towards its active verb (-pigwa: -piga)
OWN_PASSIVE = {"zaliwa", "shindwa", "paswa", "elewa", "itwa", "pewa", "ambiwa", "fanikiwa", "lewa", "ruhusiwa", "patwa", "olewa"}
# Rare stems that swallow common words: chafu 'dirty' is not -afu, wakawa 'they became' is not -kawa
NOT_VERBS = {"nya", "badala", "afu", "cha", "zia", "wia", "kawa", "pea", "julia", "sana", "hata", "je"}
CLASS_NOTE = re.compile(r"^\[\[Appendix|class subject inflected|inflected form of")


def load_dictionary():
    """entries: {key: [entry]}, key '-penda' (verb), '-zuri/a' (adjective stem) or 'kitabu' (everything else);
    forms: {token: key} for plurals, agreement forms and forms that Wiktionary lists on their own page."""
    entries, forms = collections.defaultdict(list), {}
    raw, passives = [], {}
    with gzip.open(os.path.join(DATA, "wiktionary", "swh.jsonl.gz"), "rt", encoding="utf-8") as f:
        raw = [json.loads(x) for x in f]
    for e in raw:
        w, pos = norm(e.get("word", "")).strip("-"), e.get("pos")
        if " " in w or pos not in POS_NAMES:
            continue
        heads = " ".join(h.get("expansion", "") for h in e.get("head_templates", []))
        stem = pos == "verb" and "infinitive" in heads
        key = f"-{w}" if stem else f"-{w}/a" if pos in ("adj", "num", "det", "pron") and "(declinable)" in heads else w
        glosses = []
        for s in e.get("senses", []):
            if pos == "verb" and not stem and not s.get("form_of"):
                continue                             # pages for single verb forms (nakupenda, sitaki): the analyser's job
            g = (s.get("glosses") or [""])[-1]
            if set(s.get("tags", [])) & SKIP_TAGS or not g:
                continue
            target = (s.get("form_of") or s.get("alt_of") or [{}])[0].get("word")
            if target or CLASS_NOTE.search(g):
                m = re.match(r"(\w+) form of -?[\w']+: (.+)", g)
                if m and stem and (m.group(1) != "Passive" or w in OWN_PASSIVE):                       # 'Passive form of -zaa: to be born': a verb worth its own card
                    glosses.append(m.group(2))
                elif stem and g.startswith("Passive form of") and target:
                    passives[w] = norm(target).strip("-")
                elif stem and target:                # '-fanyia: applicative form of -fanya', without a meaning
                    e.setdefault("_of", norm(target).strip("-"))
                elif target and not stem and not CLASS_NOTE.search(g):
                    forms.setdefault(w, ("verb" if pos == "verb" else "word", norm(target)))
                continue
            glosses.append(g)
        if glosses:
            e["_glosses"] = glosses
            entries[key].append(e)
        elif e.get("_of"):
            e["_glosses"] = []
            entries[key].append(e)
        if stem:
            continue
        for fm in e.get("forms", []):
            f_, tags = norm(fm.get("form", "")), set(fm.get("tags", []))
            if not f_ or " " in f_ or "-" in f_ or f_ == w or tags & {"table-tags", "inflection-template", "canonical"}:
                continue
            if key.endswith("/a") or "plural" in tags:
                if glosses:
                    forms.setdefault(f_, key)
    for w, t in list(forms.items()):                 # resolve 'plural of kitabu' pages
        if isinstance(t, tuple):
            b = t[1].strip("-")
            order = (f"-{b}",) if t[0] == "verb" else (b, f"-{b}/a", f"-{b}")
            forms[w] = next((k for k in order if k in entries), None)
    forms = {w: k for w, k in forms.items() if k}
    for w in passives:
        entries.pop(f"-{w}", None)                   # any second sense of a regular passive ('be defeated') goes with it
    for w in NOT_VERBS:
        entries.pop(f"-{w}", None)
    return entries, forms, passives


def noun_plural(e):
    if e.get("pos") != "noun":
        return ""
    ps = [f["form"] for f in e.get("forms", []) if "plural" in f.get("tags", []) and len(f["form"]) > 2
          and not re.fullmatch(r"[IVX/]+", f["form"])]
    return ps[-1] if ps and ps[-1] != e["word"] else ""


# ------------------------------------------------------------------ sentences
def load_more():
    out = []
    with open(os.path.join(DATA, "swahili", "sentences.tsv"), encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            out.append({"id": r["id"], "src": r["source"], "text": r["text"], "en": r["english"] or "",
                        "credit": r["credit"], "link": r["link"]})
    return out


GRIM = re.compile(r"\b(rap(e|ed|es|ist)|murder\w*|kill\w*|suicid\w*|behead\w*|genocid\w*|tortur\w*|terroris\w*|massacre\w*|"
                  r"sex\w*|porn\w*|corpses?|dead bod\w+|slaughter\w*|condoms?|gay|homosexual\w*|executed)\b", re.I)
QUESTION = re.compile(r"^(je|nani|nini|wapi|lini|vipi|kwa nini|ni nini|ni nani|ni lini|ni wapi|ni saa ngapi|una)\b|\b(gani|ngapi|nini|wapi|lini)$")
EN_QUESTION = re.compile(r"^(what|who|where|when|why|how|which|is|are|do|does|did|can|could|will|would|have|has|should|am)\b")


def presentable(p):
    """The pair as printed on a card, or None if it can't be one."""
    t, en = (re.sub(r"\s+([.,!?])", r"\1", " ".join(x.split())) for x in (p["text"], p["en"]))
    if not en or re.search(r"\b(Bw|Bi|Dkt|Mr|Mrs|Dr)\.$", t):      # cut off after 'Mr.'
        return None
    if "shilingi" in t.lower() and "shilling" not in en.lower():    # MASSIVE swapped in Kenyan money only on the Swahili side
        return None
    if p["src"] == "massive":
        if bool(QUESTION.search(t)) != bool(EN_QUESTION.match(en)):
            return None
        end = "?" if EN_QUESTION.match(en) else "."
        en = re.sub(r"\bi\b", "I", en)
        return dict(p, text=t[:1].upper() + t[1:] + end, en=en[:1].upper() + en[1:] + end)
    if p["src"] in ("gv", "asp"):
        if not re.match(r'^"?[A-Z]', t) or not re.search(r'[.!?]"?$', t) or re.search(r"[@#\[\]()|/:*_…]|\.\.|http|\d{3}", t):
            return None
        if t.count('"') != en.count('"') or t.count('"') % 2:
            return None
        if re.search(r"[@#\[\]|*_]|http", en) or not re.search(r"[.!?][\"']?$", en):
            return None
        if ("?" in t) != ("?" in en):
            return None
        a, b = len(t.split()), len(en.split())
        if not 0.4 <= a / max(b, 1) <= 1.6:         # Swahili packs more into a word: far-off lengths are misaligned
            return None
        if p["src"] == "gv" and GRIM.search(en):
            return None
    return dict(p, text=t, en=en)


def build():
    code, cfg = "swh", CFG
    entries, forms, passives = load_dictionary()
    pairs, all_sents = load_tatoeba(code)
    for p in pairs:
        p.update(src="tatoeba", credit=f"Tatoeba #{p['id']} ({p['user']}) / #{p['en_id']} ({p['en_user']})")
    more = load_more()
    cased = dict(all_sents)
    cased.update((p["id"], (p["text"], "")) for p in more if p["src"] != "massive")
    fixed, written = load_form_overrides(code), load_overrides(code)
    names = proper_nouns(cased) - set(fixed) - set(written)

    counts = {s: collections.Counter() for s in WEIGHTS}
    for text, _ in all_sents.values():
        counts["tatoeba"].update(norm(t) for t in WORD_RE.findall(text))
    for p in more:
        counts[p["src"]].update(norm(t) for t in WORD_RE.findall(p["text"]))
    raw = collections.Counter()                      # occurrences per million words, weighted by source
    for s, c in counts.items():
        n = sum(c.values())
        for t, k in c.items():
            raw[t] += WEIGHTS[s] * k / n * 1e6
    seen_in = collections.Counter(t for c in counts.values() for t in c)

    for v in ("jifunza", "jiunga", "chomoza", "ulizia"):    # verbs with a hand-written meaning that Wiktionary lacks
        entries[f"-{v}"] = entries.get(f"-{v}") or [{"word": v, "pos": "verb", "_glosses": [written[f"-{v}"][0]]}]
    verbs = {k[1:]: any(e["_glosses"] for e in v) for k, v in entries.items() if k.startswith("-") and not k.endswith("/a")}
    stems = stem_table({**dict.fromkeys(passives, False), **verbs})

    def active(v):
        """-pigwa: -piga. Wiktionary derives -chaguliwa from -chagulia 'choose for', but it is the passive of -chagua."""
        a = passives.get(v)
        if not a:
            return v
        if passive_owner(a, verbs) != a:
            return passive_owner(a, verbs)
        ents = entries.get(f"-{a}", [])
        base = next((e["_of"] for e in ents if e.get("_of")), None)
        return base if base and not any(e["_glosses"] for e in ents) else a

    @functools.lru_cache(None)
    def candidates(t):
        """Every dictionary key the token could belong to."""
        out = []
        if t in entries:
            out.append(t)
        if t in forms:
            out.append(forms[t])
        for v in analyse(t, stems)[:3]:
            v = active(v)
            if f"-{v}" in entries:
                out.append(f"-{v}")
        if not out and t.endswith("ni"):             # places: shule-ni 'at school'
            b = t[:-2]
            out += [k for k in (b if b in entries else None, forms.get(b)) if k]
        if not out and f"-{t}/a" in entries:
            out.append(f"-{t}/a")
        return tuple(dict.fromkeys(out))

    # tokens with several readings: decide by how their sentences are translated
    stats = EnglishStats(pairs + [p for p in more if p["en"] and p["src"] != "massive"])
    tok_pairs = collections.defaultdict(list)
    usable = pairs + [p for p in more if p["en"]]
    for p in usable:
        p["toks"] = [norm(t) for t in WORD_RE.findall(p["text"])]
        for t in set(p["toks"]):
            if len(tok_pairs[t]) < 300:
                tok_pairs[t].append(p)
    chosen, ambiguous = {}, []

    def own_gloss(key, prof):
        return max((gloss_score(g, prof) for e in entries[key] for g in e["_glosses"]), default=0)

    for t in raw:
        if t in fixed:
            k = fixed[t]
            if k != "-":
                chosen[t] = k if k in entries else k
            continue
        if t in names or len(t) < 2:
            continue
        c = candidates(t)
        if not c:
            continue
        if len(c) > 1:
            prof = english_profile(tok_pairs[t], stats)
            score = {k: own_gloss(k, prof) + 0.06 * (not k.startswith("-") or k.endswith("/a")) - 0.02 * i
                     for i, k in enumerate(c)}
            best = max(c, key=score.get)
            ambiguous.append((raw[t], t, best, score))
            chosen[t] = best
        else:
            chosen[t] = c[0]
    for t, k in list(chosen.items()):                # whole entries merged or dropped by hand: '-onesha<TAB>-onyesha'
        if k.startswith("-") and k in fixed:
            if fixed[k] == "-":
                del chosen[t]
            else:
                chosen[t] = fixed[k]

    cnt, surfaces, spread = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(set)
    for t, k in chosen.items():
        cnt[k] += raw[t]
        surfaces[k][t] += round(raw[t])
        spread[k] |= {s for s in counts if counts[s][t]}
    for k in cnt:                                    # a word found in one kind of text only is usually a topic word
        cnt[k] *= {1: 0.4, 2: 0.8}.get(len(spread[k]), 1)
    by_key = collections.defaultdict(list)
    for p in usable:
        p["keys"] = [chosen.get(t, t) for t in p["toks"]]
        for t, k in zip(p["toks"], p["keys"]):
            by_key[k].append((p, t))

    out, rank_of, needs = [], {}, []
    for k, c in cnt.most_common():
        plain = k[:-2] if k.endswith("/a") else k
        if not word_ok(code, plain.strip("-")) or written.get(plain, ("",))[0] == "-":
            continue                                 # meaning '-' in the overrides: not a word to teach
        ents = [e for e in entries.get(k, []) if e["_glosses"]]
        prof = english_profile([p for p, _ in by_key[k]], stats)
        mean, idx = best_meaning([e["_glosses"] for e in ents], prof) if ents else ("", -1)
        if not mean and plain not in written:
            needs.append((k, c, entries[k][0].get("_of", "") if entries.get(k) else ""))
            continue
        main = ents[idx] if ents else {}
        pos = POS_NAMES.get(main.get("pos"), "")
        ipa = next((s["ipa"] for e in [main] + ents for s in e.get("sounds", []) if s.get("ipa")), "")
        plural = noun_plural(main)
        if chosen.get(norm(plural)) != k:            # Wiktionary also lists plurals nobody uses (makosefu 'shortages')
            plural = ""
        rank_of[k] = len(out) + 1
        out.append({"word": plain, "reading": ipa, "pos": pos, "meaning": mean, "rank": len(out) + 1, "key": k,
                    "count": c, "plural": plural})
        if len(out) >= int(cfg["size"] * POOL):
            break
    apply_overrides(code, out)

    # example sentences
    s_audio, w_audio = load_tatoeba_audio(code), load_commons_audio(code)
    cards, blocked = {}, blocked_ids(code)
    used = set()

    def pick(e):
        k, mw = e["key"], meaning_words(e["meaning"])
        best = None
        for p, surface in by_key.get(k, []):
            n = len(p["toks"])
            if not 3 <= n <= 13 or p["id"] in blocked:
                continue
            if p["id"] not in cards:
                cards[p["id"]] = presentable(p)
            q = cards[p["id"]]
            if not q or q["text"].lower() in used:
                continue
            miss = bool(mw) and not (mw & set(re.findall(r"[a-z]+", q["en"].lower())))
            hard = sum(1 for x in p["keys"] if rank_of.get(x, 10**6) > max(2400, e["rank"]))
            score = (6 * miss + 2 * hard + SOURCE_COST[p["src"]] - 2 * (p["id"] in s_audio)
                     + 0.5 * abs(n - 7), len(q["text"]), p["id"])
            if (best is None or score < best[0]) and sentence_ok(code, q) and find_span(q["text"], surface):
                best = (score, q, surface)
        return best

    for e in out:
        best = pick(e)
        if best:
            _, p, surface = best
            a, b = find_span(p["text"], surface)
            t = p["text"]
            used.add(t.lower())
            e["sentence"] = esc(t[:a]) + "<b>" + esc(t[a:b]) + "</b>" + esc(t[b:])
            e["cloze"] = esc(t[:a]) + '<span class="blank">' + "_" * max(3, b - a) + "</span>" + esc(t[b:])
            e["sentence_en"], e["credit"], e["src"], e["link"] = p["en"], p["credit"], p["src"], p.get("link", "")
            if p["id"] in s_audio:
                e["sent_audio"] = s_audio[p["id"]]
            e["sid"] = p["id"]
        stem = e["word"].strip("-")
        wa = w_audio.get(stem) or w_audio.get(e["word"])
        if wa:
            e["word_audio"] = wa[0]
        e["tags"] = ([e["pos"].split(",")[0].replace(" ", "_")] if e["pos"] else []) + [t for t in e.get("tags", []) if t == "meaning_edited"]
        if e["pos"] == "noun" and e.get("plural"):
            e["pos"] = f"noun, plural {e['plural']}"
        if e["key"].startswith("-") and stem in KEEPS_KU:
            e["word"] = f"-{stem} ({'kw' if stem in ('enda', 'isha') else 'ku'}{stem})"
    out = finalize(out, cfg["size"])

    # for reviewing the word list, and so that recordings of the deck's words are downloaded first
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    with open(f"{d}/word_forms.tsv", "w", encoding="utf-8") as f:
        f.write("rank\tword\tper million\tsentence\ttokens counted\n")
        for e in out:
            f.write(f"{e['rank']}\t{e['word']}\t{e['count']:.0f}\t{e.get('sid', '')}\t" +
                    " ".join(f"{t}:{n}" for t, n in surfaces[e["key"]].most_common(6)) + "\n")
    with open(f"{d}/names.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(names)) + "\n")
    with open(f"{d}/not_in_deck.tsv", "w", encoding="utf-8") as f:
        f.write("kind\ttoken\tper million\tnote\n")
        for t, c in raw.most_common(12000):
            if t not in chosen and t not in names and fixed.get(t) != "-":
                f.write(f"unknown\t{t}\t{c:.0f}\t{seen_in[t]} sources\n")
        for k, c, of in needs[:600]:
            f.write(f"no meaning\t{k}\t{c:.0f}\t{'from -' + of if of else ''}\n")
        for c, t, best, score in sorted(ambiguous, reverse=True)[:1500]:
            f.write(f"ambiguous\t{t}\t{c:.0f}\t{best} <- " + " ".join(f"{k}:{v:.2f}" for k, v in score.items()) + "\n")
    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)
    with open(os.path.join(DATA, "wanted", "swh.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(w for e in out for w in dict.fromkeys((e["word"].split(" ")[0].strip("-"), e["word"].split(" ")[0]))) + "\n")

    sources = [
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Meanings, parts of speech and IPA"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("African Storybook, from the Global ASP source texts", "https://www.africanstorybook.org", "CC BY 4.0",
         "Word frequencies, example sentences and translations"),
        ("Global Voices, collected by CASMACAT and OPUS (J. Tiedemann, 2012)", "https://globalvoices.org", "CC BY 3.0",
         "Word frequencies, example sentences and translations"),
        ("MASSIVE 1.1, Amazon.com Inc., built on SLURP", "https://github.com/alexa/massive", "CC BY 4.0",
         "Word frequencies, example sentences and translations; capitals and punctuation added"),
    ]
    people = set()
    for e in out:
        if e.get("sent_audio"):
            people.add((e["sent_audio"]["user"], e["sent_audio"]["licence"], "sentence recordings on Tatoeba"))
        if e.get("word_audio"):
            a = e["word_audio"]
            people.add((a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}"))
    return cfg, out, sources, sorted(people)
