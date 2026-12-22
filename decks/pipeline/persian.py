"""Persian spelling and word forms for lang_wikt.py: one spelling per word, and which dictionary word a token belongs to.
Nothing here is copied from a source; the verb stems are written by Cloze Enough."""
import re, unicodedata

ZWNJ = "\u200c"
MARKS = "\u064b-\u0655\u0670"                     # short vowels, tashdid, tanvin, hamza above: usually left out
CONTROLS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff\u0640]")   # direction marks and stretched letters
ARABIC = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ھ": "ه", "ہ": "ه"})
FOLD = str.maketrans({"أ": "ا", "إ": "ا", "ؤ": "و", "ٱ": "ا"})
L = "[\u0621-\u064a\u066e-\u06d3]"


def clean(text):
    """A sentence as shown on the card: Persian letters instead of their Arabic look-alikes, no stray marks, and the
    half-space standard spelling asks for: 'می روم' -> 'می‌روم', 'کتاب ها' -> 'کتاب‌ها'."""
    text = CONTROLS.sub("", text).translate(ARABIC)
    text = re.sub("[\u064c-\u0653\u0655\u0670]", "", text)          # keeps tanvin (واقعاً) and ezafe hamza (خانهٔ)
    text = re.sub(f"{ZWNJ}+", ZWNJ, text)
    text = re.sub(f"(?<!{L})(ن?می)[ {ZWNJ}]+(?={L})", rf"\1{ZWNJ}", text)
    text = re.sub(f"(?<={L})[ {ZWNJ}]+(ها(?:یی|ی|یم|یت|یش|یمان|یتان|یشان)?)(?!{L}|{ZWNJ})", rf"{ZWNJ}\1", text)
    text = re.sub(f"(?<={L})[ ]+(مان|تان|شان|ترین|تری|تر)(?!{L}|{ZWNJ})", rf"{ZWNJ}\1", text)      # بیش تر
    text = re.sub(f"(?<=ه)[ ]+(ام|ات|اش|ای|ایم|اید|اند)(?!{L}|{ZWNJ})", rf"{ZWNJ}\1", text)       # خسته ام
    return re.sub(f"{ZWNJ}(?!{L})|(?<!{L}){ZWNJ}", "", text)


def fold(w):
    """Key for a word: the spellings people mix (تأثیر / تاثیر, واقعاً / واقعا) become one."""
    w = CONTROLS.sub("", w).translate(ARABIC).translate(FOLD)
    w = re.sub(f"[{MARKS}]", "", w).strip(ZWNJ)
    return re.sub("(?<=..ا)ء$", "", re.sub("(?<=[او])ئی", "یی", w))      # جائی = جایی, امضاء = امضا


def modern(w):
    """The current standard spelling of a headword: پائین -> پایین."""
    return re.sub("(?<=[او])ئی", "یی", w.translate(ARABIC))


def span_pattern(surface):
    """Regex for a folded token in a cleaned sentence, with the marks and hamzas folding removed."""
    alt = {"ا": "[اأإ]", "و": "[وؤ]", "ی": "[یئ]"}
    body = "".join(alt.get(c, re.escape(c)) + f"[{MARKS}]*" for c in surface)
    return f"(?<!{ZWNJ}){body}ء?(?![{MARKS}{ZWNJ}])"        # خانه is not the first half of خانه‌ها


# ------------------------------------------------------------------ verbs
# infinitive: present stem (stems in ا and و take ی before endings: گوی, آی). Commonest first: they win shared forms.
STEMS = """بودن باش|شدن شو|کردن کن|داشتن دار|خواستن خواه|توانستن توان|گفتن گوی|رفتن رو|آمدن آی|دادن ده|دانستن دان|دیدن بین
گرفتن گیر|زدن زن|خوردن خور|ماندن مان|بردن بر|آوردن آور|گذاشتن گذار|ساختن ساز|نوشتن نویس|یافتن یاب|شناختن شناس|شنیدن شنو
نشستن نشین|گشتن گرد|گذشتن گذر|ریختن ریز|سوختن سوز|پختن پز|فروختن فروش|آموختن آموز|انداختن انداز|پرداختن پرداز|دوختن دوز
باختن باز|تاختن تاز|نواختن نواز|آمیختن آمیز|گریختن گریز|آویختن آویز|برخاستن برخیز|شکستن شکن|بستن بند|پیوستن پیوند|جستن جوی
شستن شوی|رستن ره|کشتن کش|مردن میر|سپردن سپار|شمردن شمار|فشردن فشار|آزردن آزار|افتادن افت|ایستادن ایست|فرستادن فرست
نهادن نه|گشودن گشای|ربودن ربای|سرودن سرای|افزودن افزای|پیمودن پیمای|ستودن ستای|فرمودن فرمای|نمودن نمای|آسودن آسای|آلودن آلای
آزمودن آزمای|زدودن زدای|چیدن چین|آفریدن آفرین|گزیدن گزین|پذیرفتن پذیر|رفتن رو|خفتن خواب|کوفتن کوب|شتافتن شتاب|بافتن باف
شکافتن شکاف|تافتن تاب|انگیختن انگیز|افروختن افروز|دوشیدن دوش|کاشتن کار|انگاشتن انگار|پنداشتن پندار|نگاشتن نگار|گماشتن گمار
افراشتن افراز|انباشتن انبار|برداشتن بردار|برگشتن برگرد|زیستن زی|گریستن گری|نگریستن نگر|دانستن دان|توانستن توان|بایستن بای
خواندن خوان|راندن ران|پراندن پران|رساندن رسان|نشاندن نشان|کشاندن کشان|ترساندن ترسان|چرخاندن چرخان|سوزاندن سوزان|گذراندن گذران
گرداندن گردان|فهماندن فهمان|رهاندن رهان|پوشاندن پوشان|خنداندن خندان|لرزاندن لرزان|چسباندن چسبان|خواباندن خوابان|کندن کن|آکندن آکن
افکندن افکن|پراکندن پراکن|گستردن گستر|پروردن پرور|فشاندن فشان|دمیدن دم|شایستن شای|گسستن گسل"""
# spoken present stems, only used after می / ب / ن: میگم, برم, میشه, می‌تونم
SPOKEN = {"گفتن": "گ", "رفتن": "ر", "شدن": "ش", "دادن": "د", "خواستن": "خوا", "آمدن": "آ", "دانستن": "دون", "توانستن": "تون",
          "گذاشتن": "ذار", "نشستن": "شین", "خواندن": "خون", "ماندن": "مون", "آوردن": "آر"}
FIXED = {   # to be, and forms no rule gives
    "بودن": "بود نبود است هستم هستی هست هستیم هستید هستند نیستم نیستی نیست نیستیم نیستید نیستند نباش باد نباشد هستن نیستن".split(),
    "گفتن": ["بگو", "نگو"], "گذاشتن": ["بذار", "نذار"], "آمدن": ["بیا", "نیا"], "رفتن": ["برو", "نرو"], "شدن": ["بشو", "نشو"], "دادن": ["بده", "نده"],
    "شستن": ["بشور", "بشوی"], "جستن": ["بجو"], "نهادن": ["بنه"], "بایستن": ["باید", "بایستی", "بایست", "نباید"],
    "توانستن": ["می‌توان", "نمی‌توان", "بتوان", "نتوان", "میتوان", "نمیتوان"], "گشتن": ["گردد", "گردند"],
    "داشتن": ["داره", "دارن", "دارین", "نداره", "ندارن"], "ایستادن": ["وایسا", "وایستا"],
}
# their bare present forms (کنم, شود) are common as the second half of compound verbs; for other verbs they are mostly nouns
LIGHT = "کردن شدن داشتن دادن گرفتن زدن خوردن آوردن رفتن آمدن گذاشتن بردن ساختن یافتن گفتن دیدن خواستن توانستن دانستن بودن".split()
END_PAST = ["", "م", "ی", "یم", "ید", "ند"]
END_PRES = ["م", "ی", "د", "یم", "ید", "ند"]
END_SPOKEN = ["م", "ی", "ه", "یم", "ید", "ین", "ن", "ند", "د"]


def _pre(prefix, stem):
    """Join بـ / نـ to a stem: ب + آی -> بیای, ن + افتاد -> نیفتاد."""
    if stem.startswith("آ"):
        return [prefix + "یا" + stem[1:]]
    if stem.startswith("ا"):
        return [prefix + "ی" + stem[1:], prefix + "ی" + stem] if not stem.startswith("ای") else [prefix + stem]
    return [prefix + stem]


def verb_forms(infinitives):
    """form -> infinitive, for the dictionary's verbs. infinitives: every single-word verb in the dictionary."""
    stems = {}
    for item in re.split(r"[|\n]", STEMS):
        inf, st = item.split(" ")
        stems.setdefault(inf, st)
    order = [v for v in stems if v in infinitives]
    order += sorted(v for v in infinitives if v not in stems and v.endswith("یدن") and len(v) > 4)
    out = {}

    def add(form, inf):
        if form != inf:
            out.setdefault(form, inf)

    def mi(stem_form, inf):
        for neg in ("", "ن"):
            add(f"{neg}می{ZWNJ}{stem_form}", inf)
            add(f"{neg}می{stem_form}", inf)
            if stem_form.startswith("آ"):
                add(f"{neg}میا{stem_form[1:]}", inf)

    for inf in LIGHT:
        if inf in order:
            for e in END_PRES:
                add(stems[inf] + e, inf)
    # spoken forms come second, so a clear written form of another verb always wins over them
    for inf in order:
        past = inf[:-1]
        add("ن" + inf, inf)
        for f in FIXED.get(inf, []):
            add(f, inf)
        for e in END_PAST:
            add(past + e, inf)
            mi(past + e, inf)
            for n in _pre("ن", past):
                add(n + e, inf)
        for part in [past + "ه"] + [n + "ه" for n in _pre("ن", past)]:
            add(part, inf)
            for e in ("ام", "ای", "ایم", "اید", "اند", "است"):
                add(part + ZWNJ + e, inf)
        pres = stems.get(inf) or inf[:-3]
        if inf == "کشتن":        # می‌کشد is nearly always کشیدن 'to pull, to smoke'
            continue
        for e in END_PRES:
            mi(pres + e, inf)
            if inf not in stems and len(pres) < 3:      # بدنی is 'bodily', not from دنیدن
                continue
            for n in _pre("ب", pres) + _pre("ن", pres):
                add(n + e, inf)
        if not pres.endswith("ی") and (inf in stems or len(pres) > 2):
            for n in _pre("ب", pres) + _pre("ن", pres):
                if len(n) > 2:
                    add(n, inf)
    for inf in order:
        pres = stems.get(inf) or inf[:-3]
        if inf not in SPOKEN and (inf not in stems or len(pres) < 2):
            continue
        sp = SPOKEN.get(inf, pres)
        for e in END_SPOKEN:
            mi(sp + e, inf)
            if len(sp + e) > 1:
                for n in _pre("ب", sp) + _pre("ن", sp):
                    if len(n + e) > 2:
                        add(n + e, inf)
    return out


# ------------------------------------------------------------------ nouns, adjectives
SUFFIXES = ["هایشان", "هایمان", "هایتان", "هایی", "هایم", "هایت", "هایش", "های", "هام", "هات", "هاش", "ها",
            "ترین", "تری", "تر", "یمان", "یتان", "یشان", "مان", "تان", "شان", "یان", "ان", "ایم", "اید", "اند", "ام", "ات", "اش",
            "ای", "یی", "یم", "یت", "یش", "ست", "ید", "ند", "ی", "م", "ت", "ش", "ه"]
NO_SUFFIX = set("را که و تا نه ای تر هر ده سه دو در از با به هم ما یا".split())     # short function words that take no such endings


def bases(token):
    """Words the token could be a form of, longest ending removed first: [(base, sure)]. 'sure' means a half-space or
    an unmistakable ending marks the suffix; the others need the base to be the commoner word."""
    out = []
    for s in SUFFIXES:
        if not token.endswith(s) or len(token) - len(s) < 2:
            continue
        b = token[:-len(s)]
        sure = (s.startswith("ی") and b[-1] in "او") or b.endswith(ZWNJ) or (s.startswith("ها") and len(b) > 2)
        b = b.rstrip(ZWNJ)
        if b in NO_SUFFIX:
            continue
        out.append((b, sure))
        if s in ("ان",) and b.endswith("گ"):       # بچگان, پرندگان: base in ه
            out.append((b[:-1] + "ه", False))
        if s in ("ی", "ای") and b.endswith("گ"):
            out.append((b[:-1] + "ه", False))
    return out


IPA = [("t͡ʃ", "ch"), ("d͡ʒ", "j"), ("tʃ", "ch"), ("dʒ", "j"), ("eɪ", "ey"), ("ej", "ey"), ("oʊ", "ow"), ("ow", "ow"), ("ɒ", "â"), ("ɑ", "â"),
       ("æ", "a"), ("ʃ", "sh"), ("ʒ", "zh"), ("χ", "kh"), ("x", "kh"), ("ɢ", "gh"), ("ɣ", "gh"), ("ʁ", "gh"), ("q", "gh"),
       ("ɡ", "g"), ("ɟ", "g"), ("c", "k"), ("ʔ", "'"), ("ɾ", "r"), ("ɹ", "r"), ("ɔ", "o"), ("j", "y"), ("ɦ", "h"), ("ŋ", "n"), ("ɲ", "n"), ("ɴ", "n"), ("ɱ", "m"), ("ɫ", "l"), ("w", "v")]


def from_ipa(sounds, word=""):
    """Tehran romanisation from the dictionary's Iranian pronunciation: [kʰe.t̪ʰɒːb̥] -> ketâb. '' if there is none."""
    best = ""
    for s in sounds:
        ipa, tags = s.get("ipa", ""), set(s.get("tags", []))
        if "Iran" in tags and "dialectal" not in tags and (not best or "formal" in tags and "formal" not in best_tags):
            best, best_tags = ipa, tags
    t = re.sub(r"[\[\]/()ˈˌ.‿ʲ'\u031a\u02bc]", "", unicodedata.normalize("NFD", best.split(",")[0].split("~")[0]))
    t = re.sub("[\u0300-\u0360\u0362-\u036f]", "", t)                       # dental, devoiced and similar marks
    t = re.sub("(?<=[ptkcʃ])ʰ", "", t).replace("ʰ", "h").replace("ʱ", "h")     # tʰ is a plain t; bɒːʰ ends in h
    t = re.sub("([^aeiouɒæɑ])ː", r"\1\1", t).replace("ː", "")               # a long consonant is written twice
    out, i = "", 0
    while i < len(t):
        for a, b in IPA:
            if t.startswith(a, i):
                out, i = out + b, i + len(a)
                break
        else:
            out, i = out + t[i], i + 1
    out = out.replace("͡", "").strip().lstrip("'").replace("dj", "jj").replace("khv", "kh")
    # spelling, not the sounds' effect on each other: donbâl, vaght (said dombâl, vakht)
    for a, b in (("نب", "b"), ("نف", "f"), ("نو", "v")):
        if a in word:
            out = out.replace("m" + b, "n" + b)
    if "ق" in word and "خ" not in word:
        out = out.replace("kh", "gh")
    out = re.sub(r"(?<![^ ])'", "", out)
    return out if " " in word else out.replace(" ", "")


def roman(r, word=""):
    """Wiktionary's romanisation in Tehran pronunciation and plain letters: kitāb -> ketâb, šab -> shab, xāna -> khâne.
    Many entries give only the classical (Dari-like) reading, with other vowels."""
    r = r.split(" / ")[-1].strip()
    # classical if it has macrons or w, or a u/i with no و/ی in the spelling to stand for it
    classical = re.search("[āīūēōw]", r) or ("u" in r and "و" not in word) or ("i" in r and "ی" not in word)
    if classical:
        r = re.sub("xw(?=[âāēī])", "x", r).replace("xwa", "xo")
        r = re.sub("aw(?=[aeiouâāēīōū])", "av", r).replace("aw", "ow").replace("ay", "ey")
        r = re.sub("i(?!y)", "e", r).replace("u", "o")
        r = r.replace("ē", "i").replace("ō", "u").replace("w", "v").replace("ov", "ow")
    r = re.sub("a$", "e", r) if word.endswith("ه") else r
    r = re.sub("([szkgc])h", r"\1'h", r)                     # two letters, not one sound: eshâl -> es'hâl
    for a, b in (("š", "sh"), ("č", "ch"), ("ž", "zh"), ("x", "kh"), ("ğ", "gh"), ("ġ", "gh"), ("q", "gh"),
                 ("ā", "â"), ("ī", "i"), ("ū", "u"), ("ē", "i"), ("ō", "u"), ("ʾ", "'"), ("ʿ", "'"), ("’", "'"), ("ʔ", "'")):
        r = r.replace(a, b)
    return re.sub("-(e|ye|i|yi)$", "", r).lstrip("'")


def phrase(w):
    """Dictionary phrases whose parts are still worth teaching from a sentence that holds the whole phrase."""
    parts = w.split(" ")
    return parts[0] in ("به", "از", "در", "با", "بر", "این", "آن", "هر", "هیچ") or parts[-1].endswith(("دن", "تن"))
