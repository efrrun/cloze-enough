"""Romanian spelling and hyphenated words, used by lang_wikt.py.

- Older text writes ş and ţ with a cedilla; standard Romanian has a comma below (ș, ț).
- Short pronouns, auxiliaries and prepositions join their neighbour with a hyphen: m-am = mă + am, într-o = în + o,
  spune-mi = spune + îmi. Each part counts as its full word, so cards show the full form.
- Some Tatoeba sentences are typed without ă, â, î, ș, ț; those are left out."""
import re, unicodedata

FOLD = str.maketrans("şţŞŢãǎÃǍ", "șțȘȚăăĂĂ")
MARKED = re.compile("[ăâîșț]", re.I)
# the full word for a shortened one, wherever it stands
SHORT = {"mi": "îmi", "ți": "îți", "l": "îl", "m": "mă", "v": "vă", "n": "nu", "c": "că", "d": "de", "ș": "și",
         "într": "în", "dintr": "din", "printr": "prin", "întreab": "întreabă", "las": "lasă"}
IS_AFTER = {"nu", "ce", "care", "cine", "unde", "cum", "că", "așa", "asta", "ăsta", "aia", "ăla", "aici", "acolo", "când", "cât", "mai", "totul"}
ENDINGS = {"ul", "ului", "uri", "urile", "urilor", "ii", "iul"}     # site-ul, York-ul: the noun's own ending


def fold(s):
    s = s.translate(FOLD)
    return {"sînt": "sunt", "sîntem": "suntem", "sînteți": "sunteți"}.get(s, s)


def clean(text):
    return re.sub("[\u200b\u200e\ufeff]", "", unicodedata.normalize("NFC", text)).translate(FOLD).strip()


def split(token, vocab):
    """m-am -> mă, am; după-amiază stays whole because the dictionary has it."""
    if "-" not in token or token in vocab:
        return [token]
    parts, out = token.split("-"), []
    for i, p in enumerate(parts):
        prev, after = parts[i - 1] if i else "", parts[i + 1] if i + 1 < len(parts) else ""
        if p in ENDINGS and prev:
            continue
        if p == "s":                                    # s-a = se a, s-o = să o, că-s = că sunt
            out.append("să" if after == "o" else "se" if after else "sunt")
        elif p == "i":                                  # nu-i = nu este, i-am = îi am, dă-i = dă îi
            out.append("este" if prev in IS_AFTER and not after else "îi")
        elif p == "și" and (after or prev):             # și-a, să-și
            out.append("își")
        else:
            out.append(SHORT.get(p, p))
    return [p for p in out if p]


def unmarked_words(vocab):
    """{'stiu': 'știu'}: words that only exist with their marks, for spotting text typed without them."""
    strip = lambda w: "".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c))
    return {strip(w) for w in vocab if MARKED.search(w)} - set(vocab)


def typed_without_marks(text, tokens, unmarked):
    return not MARKED.search(text) and any(t in unmarked for t in tokens)


# endings the dictionary's tables sometimes lack, and what to put back: problemele > problemă, intrarea > intrare
REBUILD = [("ului", ["", "u"]), ("ul", ["", "u"]), ("urile", [""]), ("urilor", [""]), ("uri", [""]), ("iile", ["ie"]), ("iilor", ["ie"]),
           ("iei", ["ie"]), ("ia", ["ie"]), ("ea", ["e"]), ("ele", ["ă", "", "e"]), ("elor", ["ă", "", "e"]), ("ile", ["e", "ă"]),
           ("ilor", ["", "e", "ă"]), ("le", [""]), ("lui", [""]), ("a", ["ă"]), ("ească", ["i"]), ("iască", ["i"]), ("eze", ["a"]),
           ("ezi", ["a"]), ("ez", ["a"]), ("ii", ["", "e"]), ("e", ["ă"]), ("i", ["", "e"]), ("ă", [""])]


def link_forms(raw, lemmas, form2lemma, fixed):
    """Point each token at its dictionary word. A form several words share goes to the one whose other forms are commonest.
    A past participle counts as its verb (am spus > spune) unless fixed keeps it as a word (obosit 'tired').
    Returns the tokens that count as another word although the dictionary also lists them."""
    owners, participles, strength = {}, {}, {}
    for w, entries in lemmas.items():
        for e in entries:
            for f in e.get("forms", []):
                form, tags = f.get("form", "").lower().translate(FOLD), set(f.get("tags", []))
                if " " in form or not tags or tags & {"canonical", "obsolete", "archaic", "alternative", "table-tags", "inflection-template"}:
                    continue
                owners.setdefault(form, set()).add(w)
                if e.get("pos") == "verb" and {"participle", "past"} <= tags:
                    participles.setdefault(form, set()).add(w)
    for form, ws in owners.items():
        for w in ws:
            strength[w] = strength.get(w, 0) + raw.get(form, 0) / len(ws)
    best = lambda ws, t: max(sorted(ws), key=lambda w: strength.get(w, 0) + raw.get(w, 0) - (w == t) * raw.get(w, 0))
    as_verb = {}
    for t in raw:
        if t in participles and fixed.get(t) != t:
            as_verb[t] = best(participles[t], t)
    for t in raw:
        if t in lemmas:
            continue
        if owners.get(t):
            form2lemma[t] = best(owners[t], t)
        elif form2lemma.get(t) not in lemmas:
            for end, news in REBUILD:
                bases = [t[:-len(end)] + n for n in news if t.endswith(end) and len(t) > len(end) + 2]
                b = next((b for b in bases if b in lemmas), None) or next((form2lemma[b] for b in bases if form2lemma.get(b) in lemmas), None)
                if b:
                    form2lemma[t] = b
                    break
    for t in list(raw):
        if t not in as_verb and form2lemma.get(t) in as_verb and t not in lemmas:
            form2lemma[t] = as_verb[form2lemma[t]]
    form2lemma.update(as_verb)
    return {t for t in as_verb if t in lemmas}
