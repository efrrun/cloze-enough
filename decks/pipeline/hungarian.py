"""Hungarian word forms that the dictionary's inflection tables leave out: verbs with a separable prefix (eljött = el + jön),
possessed nouns with a case ending (táskáját = táska), imperatives (próbáld), -ik verbs in the first person (dolgozom),
adverbial participles (fekve) and infinitives with a person ending (fejeznem)."""
import collections, re

PREFIXES = ("vissza", "hozzá", "össze", "tovább", "keresztül", "körül", "végig", "hátra", "félre", "előre", "haza", "szét",
            "tönkre", "bele", "utána", "alá", "oda", "ide", "elő", "meg", "fel", "föl", "túl", "neki", "agyon", "közbe", "észre",
            "el", "le", "ki", "be", "át", "rá", "fenn", "ott", "itt", "benn", "részt")
VOWEL = "aáeéiíoóöőuúüű"
IMPERATIVE = r"(?:(?:[ae]k|[áé]l|[eoö]n|[uü]nk|[oeö]tok|[ae]tok|[oeö]tek|[ae]n[ae]k|[ae]m|[ae]d|d|a|e|uk|ük|átok|étek|ák|ék)?)$"
CASES = re.compile(r"(.+?)(?:val|vel|nak|nek|ban|ben|ba|be|b[óő]l|r[óő]l|t[óő]l|ra|re|n[áé]l|hoz|hez|höz|ért|ig|ként|kor|[oeöa]?t|[oeö]?n)$")
ASSIMILATED = re.compile(r"(.+?)([bcdfghjklmnprstvz])\2[ae]l$")              # vonattal = vonat + val


POSSESSED = re.compile(r"(?:first|second|third)-person (?:singular|plural) (?:single|multiple)-possession possessive of (\w+)")
CASE_NOTE = re.compile(r"\s*\([^()]*(?<!\w)-\w+/-\w+[^()]*\)|\s*:? (?<!\w)-\w+/-\w+(?:/-\w+)*")     # 'to help (someone: -nak/-nek)'


def plain_gloss(gloss):
    """Without case notes and explanations in brackets: 'danger (exposure to liable harm)'."""
    g = re.sub(r"\s*\([^()]*\)", "", CASE_NOTE.sub("", gloss)).strip(" ,;:")
    return g or gloss


def possessor(gloss):
    """'third-person singular single-possession possessive of név': név."""
    m = POSSESSED.match(gloss)
    return m and m.group(1)


def shorten(s):
    """táská- before an ending is táska, körté- is körte."""
    return s[:-1] + {"á": "a", "é": "e"}[s[-1]] if s[-1:] in ("á", "é") else s


def imperative_stems(verb):
    """próbál: próbálj, néz: nézz, siet: siess, fordít: fordíts; -ik verbs without -ik."""
    s = verb[:-2] if verb.endswith("ik") and len(verb) > 4 else verb
    if len(s) < 2:
        return []
    if s.endswith("sz"):
        return [s[:-2] + "ssz"]
    if s[-1] in "sz":
        return [s + s[-1]]
    if s[-1] == "t":
        return [s[:-1] + "ss"] if s[-2] in "aeoöiuü" else [s + "s"]
    return [s + "j"]


def verb_forms(verbs):
    """Generated forms: imperative stem -> verb, and whole words -> verb."""
    stems, words = {}, {}
    for v in sorted(verbs, key=len):
        base = v[:-2] if v.endswith("ik") and len(v) > 4 else v
        for s in imperative_stems(v):
            stems.setdefault(s, v)
        if v.endswith("ik"):
            for e in ("om", "em", "öm"):
                words.setdefault(base + e, v)
        for e in ("va", "ve"):
            words.setdefault(base + e, v)
        for e in ("d",):                              # short imperative: próbáld, engedd, mutasd
            words.setdefault(base + e, v)
            for s in imperative_stems(v):
                words.setdefault(re.sub(r"([sz])\1$|ssz$", lambda m: "sz" if m.group() == "ssz" else m.group(1), s) + e, v)
        for link in ("", "a", "e"):
            for e in ("nom", "nem", "nöm", "nod", "ned", "nöd", "nia", "nie", "nunk", "nünk", "notok", "netek", "nötök", "niuk", "niük"):
                words.setdefault(base + link + e, v)
    return stems, words


def link(raw, lemmas, form2lemma):
    """Point sentence tokens without a dictionary word at the word they are a form of. Returns the prefixed verbs seen in
    the sentences that the dictionary lacks, with their counts."""
    for t, b in list(form2lemma.items()):              # életét: élete: élet
        if b not in lemmas and b in form2lemma:
            form2lemma[t] = form2lemma[b]
    verbs = {w for w, es in lemmas.items() if " " not in w and any(e.get("pos") == "verb" for e in es)}
    stems, words = verb_forms(verbs)
    imperative = re.compile(IMPERATIVE)

    def known(t):
        return t if t in lemmas else form2lemma[t] if form2lemma.get(t) in lemmas else None

    def as_verb(t):
        b = known(t)
        if b in verbs:
            return b
        if t in words:
            return words[t]
        for m in range(len(t), 1, -1):
            if t[:m] in stems and imperative.match(t[m:]):
                return stems[t[:m]]
        return None

    def as_noun(t):
        for m in (CASES.match(t), ASSIMILATED.match(t)):
            if not m:
                continue
            for n in range(len(m.group(1)), min(len(t), len(m.group(1)) + 2)):      # endings overlap: könyveme+t, könyvem+et
                for s in (t[:n], shorten(t[:n])):
                    if len(s) > 2 and known(s) and known(s) not in verbs:
                        return known(s)
            if m.re is ASSIMILATED:
                for s in (m.group(1) + m.group(2), shorten(m.group(1) + m.group(2))):
                    if known(s) and known(s) not in verbs:
                        return known(s)
        return None

    missing = collections.defaultdict(collections.Counter)
    for t in raw:
        if known(t):
            continue
        if t.endswith("-e") and known(t[:-2]):        # question particle: van-e
            form2lemma[t] = known(t[:-2])
            continue
        b, lacking = as_verb(t), False
        if not b:
            for p in PREFIXES:
                if t.startswith(p) and len(t) - len(p) >= 3:
                    v = as_verb(t[len(p):])
                    if v:
                        b = p + v if p != "föl" else "fel" + v
                        if b not in lemmas:
                            missing[b][t] += raw[t]
                            b, lacking = None, True
                        break
        b = b or (None if lacking else as_noun(t))
        if b:
            form2lemma[t] = b
    return missing
