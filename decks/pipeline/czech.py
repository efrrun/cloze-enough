"""Czech word forms, used by lang_wikt.py.

- Negated verbs are written as one word: nemám = ne + mám. They count as the verb (mít).
- -li ('if') hangs on a verb with a hyphen (je-li), and a spoken jsi shrinks to -s: ses = se + jsi, žes = že + jsi.
- The dictionary lists a word's relatives (dělat / udělat, učitel / učitelka, rychlý / rychle) next to its inflected
  forms. Relatives are words of their own here; only inflected forms count as another word.
- Some Tatoeba sentences are typed without háčky and čárky; those are left out, and so are
  a few common grammar mistakes."""
import re, unicodedata

MARKED = re.compile("[áčďéěíňóřšťúůýž]", re.I)
JOINED = {"ses": ["se", "jsi"], "sis": ["si", "jsi"], "žes": ["že", "jsi"], "tys": ["ty", "jsi"], "cos": ["co", "jsi"],
          "byls": ["byl", "jsi"], "měls": ["měl", "jsi"], "zač": ["za", "co"], "oč": ["o", "co"], "nač": ["na", "co"]}
RELATIVE = {"perfective", "imperfective", "feminine", "masculine", "noun", "adverb", "adjective", "relational", "diminutive",
            "abstract-noun", "possessive", "agent", "determinate", "indeterminate", "iterative", "frequentative", "noun-from-verb",
            "augmentative", "demonym", "verb"}
NOT_FORMS = {"canonical", "obsolete", "archaic", "alternative", "table-tags", "inflection-template", "romanization", "class"}

CAPITAL = {"vánoce": "Vánoce"}      # shown with its capital letter on the card
TYPO = re.compile(r"\b(?:a|kdy)?by (?:jsem|jsi|jsme|jste)\b|\b(?:proti|k|ke) mě\b", re.I)   # by jsi for bys, ke mě for ke mně


def fold(s):
    return s


def clean(text):
    return re.sub("[\u200b\u200e\ufeff\u00ad]", "", unicodedata.normalize("NFC", text)).strip()


def split(token, vocab):
    if token in JOINED:
        return JOINED[token]
    if token.endswith("-li") and len(token) > 4:
        return [token[:-3]]
    return [token]


def unmarked_words(vocab):
    """{'muze': 'může'}: words that only exist with their marks, for spotting text typed without them."""
    strip = lambda w: "".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c))
    return {strip(w) for w in vocab if MARKED.search(w)} - set(vocab)


def typed_without_marks(text, tokens, unmarked):
    return bool(TYPO.search(text)) or (not MARKED.search(text) and any(t in unmarked for t in tokens))


def negated(token):
    """nemám, but not a word like nebe: only used for tokens the dictionary has no entry or form for."""
    return token[2:] if token.startswith("ne") and len(token) > 3 else ""


def link_forms(raw, lemmas, form2lemma, fixed):
    """Point each token at its dictionary word. A form several words share goes to the one whose other forms are commonest;
    whether a token that is also a dictionary word counts as itself is left to lang_wikt.py (by its translations) or to
    ces_forms.tsv. A base word that ces_forms.tsv sends elsewhere (moci to moct) takes its forms along."""
    owners, strength = {}, {}
    for w, entries in lemmas.items():
        for e in entries:
            for f in e.get("forms", []):
                form, tags = f.get("form", "").lower(), set(f.get("tags", []))
                if form == w or " " in form or not tags or tags & NOT_FORMS or tags <= RELATIVE:
                    continue
                owners.setdefault(form, set()).add(w)
    for form, ws in owners.items():
        for w in ws:
            strength[w] = strength.get(w, 0) + raw.get(form, 0) / len(ws)
    best = lambda ws: max(sorted(ws), key=lambda w: strength.get(w, 0) + raw.get(w, 0))
    is_verb = lambda w: any(e.get("pos") == "verb" for e in lemmas.get(w, []))
    follow = lambda w: fixed[w] if fixed.get(w, "-") != "-" else w
    for t in raw:
        if owners.get(t):
            form2lemma[t] = follow(best(owners[t]))
        elif t in lemmas:
            form2lemma.pop(t, None)
        elif form2lemma.get(t) in lemmas:
            form2lemma[t] = follow(form2lemma[t])
    for t in raw:
        rest = negated(t)
        if not rest or t in lemmas or t in owners or t in fixed:
            continue
        verbs = [w for w in owners.get(rest, ()) if is_verb(w)] or ([rest] if is_verb(rest) else [])
        if fixed.get(rest, "-") != "-" and is_verb(fixed[rest]):
            form2lemma[t] = fixed[rest]
        elif verbs:
            form2lemma[t] = follow(best(verbs))
    return set()
