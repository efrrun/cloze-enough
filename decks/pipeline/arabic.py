"""Arabic script, shared by the Arabic decks: cleaning and comparing words, romanisation."""
import re, unicodedata

CONTROLS = re.compile("[\u0640\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
VOWEL_MARKS = re.compile("[\u064b-\u0655\u0670]")
WORD_RE = re.compile("[\u0621-\u063a\u0641-\u0655\u0670\u067e\u0686\u06a4]+")
LOOK = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ؤ": "و", "ئ": "ي", "ڤ": "ف", "پ": "ب", "چ": "ج"})


def clean(text):
    return " ".join(CONTROLS.sub("", unicodedata.normalize("NFC", text)).split())


def fold(w):
    """Key for a word: vowel marks, hamzas, ة / ه and ى / ي at the end do not tell words apart."""
    w = VOWEL_MARKS.sub("", CONTROLS.sub("", unicodedata.normalize("NFC", w))).translate(LOOK)
    w = re.sub("(?<=..)ه$", "ه", w.replace("ة", "ه"))
    return re.sub("(?<=.ا)ء$", "", w)


ROMAN = [("ʔ", "'"), ("ʕ", "ʿ"), ("š", "sh"), ("ḵ", "kh"), ("x", "kh"), ("ḡ", "gh"), ("ġ", "gh"), ("ɣ", "gh"), ("ž", "j"), ("ṛ", "r"), ("ḷ", "l"), ("ṃ", "m"), ("ḅ", "b"),
         ("ẕ", "z"), ("’", "'"), ("ʾ", "'"), ("‑", "-")]


def roman(r):
    """Wiktionary's romanisation in the deck's letters: šuġl -> shughl, ʔalb -> 'alb. A leading glottal stop before a
    written alif is left out (ʔana -> ana)."""
    r = unicodedata.normalize("NFC", re.split(r",| / | or ", r)[0].strip())
    for a, b in ROMAN:
        r = r.replace(a, b)
    return r
