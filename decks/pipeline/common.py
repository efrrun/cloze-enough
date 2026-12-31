"""Shared pieces of the Cloze Enough deck pipeline: note type, deck assembly, QA report, credits."""
import collections, csv, hashlib, html, json, os, random, re, shutil
import genanki

DATA = os.environ.get("CLOZE_DATA", "data/cloze_data")
OUT = os.environ.get("CLOZE_OUT", "out")


def stable_id(*parts):
    return int(hashlib.sha1("|".join(parts).encode()).hexdigest()[:8], 16) | 0x40000000


def esc(s):
    return html.escape(s or "", quote=False)


# ------------------------------------------------------------------ Tatoeba
# a no-break space between two words ("zamknął\xa0drzwi") breaks blanking the word; French "Quoi\xa0?" keeps its own
NBSP_IN_WORDS = re.compile(r"(?<=\w)[\u00a0\u202f](?=\w)")


def load_tatoeba(lang):
    """Return list of dicts: id, text, user, en, en_id, en_user (one English translation each)."""
    d = os.path.join(DATA, "tatoeba")
    sents = {}
    with open(f"{d}/{lang}_sentences.tsv", encoding="utf-8") as f:
        next(f)
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 3:
                sents[p[0]] = (NBSP_IN_WORDS.sub(" ", p[1]), p[2])
    eng = {}
    with open(f"{d}/eng_linked.tsv", encoding="utf-8") as f:
        next(f)
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) >= 3:
                eng[p[0]] = (p[1], p[2])
    pairs, seen = [], set()
    with open(f"{d}/{lang}-eng_links.tsv", encoding="utf-8") as f:
        for line in f:
            p = line.rstrip("\n").split("\t")
            if len(p) < 2 or p[0] in seen or p[0] not in sents or p[1] not in eng:
                continue
            seen.add(p[0])
            pairs.append({"id": p[0], "text": sents[p[0]][0], "user": sents[p[0]][1],
                          "en": eng[p[1]][0], "en_id": p[1], "en_user": eng[p[1]][1]})
    return pairs, sents


def load_tatoeba_audio(lang):
    d = os.path.join(DATA, "audio_tatoeba", lang)
    out = {}
    if not os.path.exists(f"{d}/_meta.tsv"):
        return out
    with open(f"{d}/_meta.tsv", encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            p = f"{d}/{r['sentence_id']}.mp3"
            if os.path.exists(p) and os.path.getsize(p) > 1000:
                out[r["sentence_id"]] = {"path": p, "user": r["username"], "licence": r["licence"]}
    return out


OTHER_ACCENTS = {"pes": re.compile(r"^Fa-afg-"),      # Afghan recordings: the Persian deck teaches the Tehran accent
                 "pan": re.compile(r"^LL-(?!Q58635\D)"),      # Hindi and Urdu speakers, linked from Punjabi entries
                 "ron": re.compile(r"^(De|Pl|Ru)-"),      # German, Polish and Russian words, linked from Romanian entries
                 "zsm": re.compile(r"^LL-(?!Q9237\D)"),      # an English recording of makan, linked from the Malay entry
                 "afr": re.compile(r"^Nl-|--sel\.")}      # ham said by a Dutch speaker; the ending -sel, not the word sel (cell)


# Languages whose Commons recordings are left out when their page names no author
DROP_UNCREDITED_AUDIO = {"rus", "swe", "fra", "vie", "por", "deu", "nld"}


def load_commons_audio(lang):
    d = os.path.join(DATA, "audio_commons", lang)
    out = {}
    if not os.path.exists(f"{d}/_meta.tsv"):
        return out
    with open(f"{d}/_meta.tsv", encoding="utf-8") as f:
        other = OTHER_ACCENTS.get(lang)
        for r in csv.DictReader(f, delimiter="\t"):
            p = f"{d}/{r['saved_as']}"
            if other and other.search(r["file"]):
                continue
            if os.path.exists(p) and os.path.getsize(p) > 1000:
                artist = re.sub(r"<[^>]+>", "", html.unescape(r.get("artist") or "")).strip()
                if not re.search(r"[^\W\d_]", artist):   # a leftover footnote such as "[1]" names nobody
                    artist = ""
                if not artist and lang in DROP_UNCREDITED_AUDIO:
                    continue
                out.setdefault(r["word"], []).append({"path": p, "file": r["file"], "licence": r["licence"], "artist": artist})
    return out


def meaning_words(meaning):
    out = set()
    for w in words_of(re.sub(r"\([^)]*\)", "", meaning)):
        if len(w) > 2:
            out |= {w, w + "s", w + "es", w + "ed", w + "d", w + "ing", w[:-1] + "ing" if w.endswith("e") else w,
                    w[:-1] + "ies" if w.endswith("y") else w, w[:-1] + "ied" if w.endswith("y") else w}
    return out


def pick_sentence(cands, used, known_rank, max_len=14, ok=None, meaning="", audio=()):
    """cands: list of (pair, tokens, hit) ; prefer sentences whose English translation uses a word of the
    card's meaning (so the example shows that sense), then short sentences made of common words, not used before.
    ok(pair, hit) can reject a candidate (rude sentence, word inside a longer compound, ...).
    Among equally easy sentences, ones with a licensed recording (ids in audio) win."""
    mw = meaning_words(meaning)
    scored = []
    for n, (pair, toks, hit) in enumerate(cands):
        if pair["id"] in used or len(toks) > max_len or len(toks) < 2:
            continue
        unknown = sum(1 for t in toks if known_rank.get(t, 10**6) > 3000)
        miss = bool(mw) and not (mw & set(re.findall(r"[a-z]+", pair["en"].lower())))
        scored.append(((miss, unknown, pair["id"] not in audio, abs(len(toks) - 7), len(pair["text"]), n), pair, hit))
    scored.sort(key=lambda x: x[0])
    for _, pair, hit in scored:
        if ok is None or ok(pair, hit):
            return pair, hit
    return None


# ------------------------------------------------------------------ sentence filters
# Example sentences must suit a paid, general-audience deck: no profanity or slurs in either language.
RUDE_EN = re.compile(r"\b(fuck\w*|shit\w*|bitch\w*|cunt\w*|dick(head)?s?|cock(s|sucker)?|pussy|bastards?|"
                     r"motherfuck\w*|asshole\w*|arsehole\w*|wank\w*|twats?|whores?|sluts?|fag\w*|nigg\w*|"
                     r"retard(ed)?|goddamn\w*|damn(ed|it)?|piss(ed)?|bollocks|crap)\b", re.I)
RUDE = {
    "yue": re.compile(r"屌|撚|閪|𨳒|𨶙|𨳊|仆街|冚家|戇鳩|on9", re.I),
    "cmn": re.compile(r"操你|他妈的|妈的|傻逼|傻屄|屄|婊子|王八蛋|狗日|鸡巴"),
    "vie": re.compile(r"\b(địt|đụ|đéo|đ\.m|đm|vãi lồn|lồn|cặc|buồi|đĩ|chó chết)\b", re.I),
    "tgl": re.compile(r"\b(putang ?ina|tang ?ina|puta|gago|gaga|tarantado|ulol|bwisit|kupal|pakshet)\b", re.I),
    "spa": re.compile(r"\b(puta\w*|joder|jodid\w*|mierda|coño|cabr[oó]n\w*|pendej\w*|chinga\w*|gilipoll\w*|maric[oó]n\w*|carajo|culero)\b", re.I),
    "fra": re.compile(r"\b(putain|merde\w*|connard\w*|connasse|salope|encul\w*|nique|niquer|bordel|pute|chiant\w*|couille\w*|bite)\b", re.I),
    "deu": re.compile(r"\b(schei(ß|ss)\w*|fick\w*|arsch\w*|hure\w*|fotze|wichser|schlampe|verdammt\w*|mist)\b", re.I),
    "por": re.compile(r"\b(porra|caralho|merda|puta\w*|foda\w*|fod[ae]r|cacete|buceta|viado)\b", re.I),
    "ita": re.compile(r"\b(cazz\w*|vaffanculo|stronz\w*|merda|puttan\w*|minchia|coglion\w*|fottut\w*)\b", re.I),
    "nld": re.compile(r"\b(kut\w*|klootzak\w*|godverdomme|tering|kanker\w*|lul|hoer\w*)\b", re.I),
    "swe": re.compile(r"\b(fan|jävla|jävel|helvete|fitta|kuk|hora|skit\w*)\b", re.I),
    "arz": re.compile(r"(?<![\u0621-\u064a])(?:[وف]?(?:ال|يا)?)(?:كس\s?(?:ك|ام\w*|أم\w*)|شرموط\w*|متناك\w*|خول(?:ات)?|عرص\w*|زبي?|طيز\w*|نيك|خرا|قحب\w*)(?![\u0621-\u064a])"),
    "rus": re.compile(r"(бля\w*|хуй\w*|хуе\w*|пизд\w*|ебат\w*|ёб\w*|еб[ау]\w*|сук[аи]|мудак\w*|говн\w*)", re.I),
    "ukr": re.compile(r"(бля\w*|хуй\w*|пизд\w*|їбат\w*|сук[аи]|мудак\w*|лайно)", re.I),
    "pol": re.compile(r"\b(kurw\w*|pierdol\w*|jeb\w*|chuj\w*|spierdal\w*|skurwysyn\w*|dziwk\w*)\b", re.I),
    "ces": re.compile(r"\b(kurv\w*|píč\w*|kokot\w*|čurák\w*|mrd\w*|jeb\w*|zjeb\w*|sr[aá][tč]\w*|sere\w*|nasr\w*|posr\w*|vysr\w*|hovn\w*|"
                      r"prdel\w*|děvk\w*|šuk\w*|buzerant\w*|zmrd\w*|debil\w*|sex\w*|znásiln\w*|penis\w*|vagín\w*|prostitut\w*)\b", re.I),
    "tur": re.compile(r"\b(siktir\w*|amına|orospu\w*|piç\w*|göt\w*|lanet)\b", re.I),
    "ind": re.compile(r"\b(anjing|bangsat|kontol|memek|ngentot|bajingan|tai)\b", re.I),
    "zsm": re.compile(r"\b(puki\w*|pukimak|butuh|kote|pantat|burit|kontol|memek|ngentot|entot|bangsat|bajingan|celaka|sial(an)?|jubur|"
                      r"konek|tetek|lancau|pelir|sundal|pelacur\w*|babi buta|haram jadah|jahanam|keparat|anjing kau|rogol\w*|merogol|dirogol|seks\w*)\b", re.I),
    "ell": re.compile(r"(γαμ\w*|μαλάκ\w*|πουτάν\w*|σκατ\w*)", re.I),
    "hun": re.compile(r"\b(\w*kurv[aá]\w*|\w*bas[sz]z?[aáodnu]\w*|\w*bassz\w*|\w*fasz\w*|picsa|picsá\w*|gec[ií]\w*|pin[aá]\w?|segg\w*|szar|szar[tb]\w*|szarul|szaros\w*|"
                      r"szarok|leszar\w*|fos|pöcs\w*|buzi\w*|ribanc\w*|retardált\w*|köcsög\w*|csöcs\w*|szop(?!r)\w*|baromarc\w*|kúr\w*|"
                      r"pedofil\w*|néger\w*|cigány\w*|szex\w*|\w*erőszakol\w*|kussolj\w*|háttérhatal\w*|globalist\w*|migráns\w*|cionis\w*)\b", re.I),
    "hin": re.compile(r"(?<![\u0900-\u097f])(चूतिय\S*|चूत|भोसड़\S*|मादरचोद|बहनचोद|भेनचोद|लंड|लौड़\S*|गांड\S*|गाँड\S*|रंडी|"
                      r"सेक्स|यौन|बलात्कार\S*|मैथुन|हस्तमैथुन|शिश्न|योनि|गुदा|स्तन\S*|वीर्य|"      # Tatoeba has many explicit Hindi sentences
                      r"हरामी|हरामज़ाद\S*|हरामजाद\S*|कुतिया|कमीन[ाेी])(?![\u0900-\u097f])"),
    "pes": re.compile("(?<![\u0621-\u06d3])(کیر|کیرم|کیری|کونی?|کون[تش]|جنده\\S*|گایید\\S*|حرا?و?مزاده\\S*|لاشی|گوه|عوضی|پدرسگ|مادرجنده|دیوث|کسکش|کس‌کش)(?![\u0621-\u06d3])"),
    "ben": re.compile(r"(?<![\u0980-\u09ff])(চুদ\S*|চোদ[নাে]\S*|মাদারচো\S*|বাঞ্চো\S*|বাল|গুদ|নুনু\S*|বাঁড়া|ধোন|খানকি\S*|মাগি|মাগী|বেশ্যা\S*|"
                      r"সেক্স\S*|যৌন\S*|ধর্ষ\S*|হস্তমৈথুন|শিশ্ন\S*|যোনি\S*|যোনী\S*|বীর্য\S*|পাছা\S*|স্তন\S*|পাকি|"
                      r"হারামি|হারামজাদ\S*|শুয়োরের বাচ্চা|কুত্তার বাচ্চা)(?![\u0980-\u09ff])"),
    "tha": re.compile(r"เย็ด|หี(?![\u0e00-\u0e7f])|ควย|เหี้ย|สัส|ไอ้สัตว์|อีดอก|กะหรี่(?!ปั๊บ|พัฟ)|ระยำ|แม่ง|เงี่ยน|ข่มขืน|อวัยวะเพศ|"
                      r"ช่วยตัวเอง|ร่วมเพศ|มีเพศสัมพันธ์|โสเภณี|เซ็กส์|เซ็กซ์|น้ำอสุจิ|หัวนม|ช่องคลอด"),
    "tam": re.compile(r"(?<![\u0b80-\u0bff])(புண்டை\S*|பூலு?|சுன்னி|கூதி\S*|ஓத்தா\S*|ஒம்மா\S*|தேவடியா\S*|தேவிடியா\S*|வேசி\S*|மயிர்|மயிரு|"
                      r"முலை\S*|பாலியல்|பாலுறவு\S*|உடலுறவு\S*|கற்பழி\S*|வன்புணர்\S*|ஆண்குறி\S*|யோனி\S*|விந்து\S*)(?![\u0b80-\u0bff])"),
    "pan": re.compile(r"(?<![\u0a00-\u0a7f])(ਚੂਤ\S*|ਲੰਡ|ਲੌੜ\S*|ਫੁੱਦ\S*|ਗਾਂਡ\S*|ਗਾਂਡੂ|ਭੈਣਚੋ\S*|ਮਾਦਰਚੋ\S*|ਰੰਡੀ|ਕੰਜਰ\S*|ਹਰਾਮੀ|ਹਰਾਮਜ਼ਾਦ\S*|"
                      r"ਕੁੱਤੀ|ਕਮੀਨ[ਾੇੀ]|ਸੈਕਸ\S*|ਬਲਾਤਕਾਰ\S*|ਯੌਨ|ਜਿਨਸੀ|ਵੇਸਵਾ\S*)(?![\u0a00-\u0a7f])"),
    "ron": re.compile(r"\b(pul[aăei]|pizd\w*|fut\w*|căca\w*|căcat\w*|rahat\w*|curv\w*|cur|curul\w*|muie|coaie\w*|bou|dracu\w*|naiba|"
                      r"târf\w*|jigodi\w*|nenoroci\w*|sex\w*|viol|violat\w*|penis\w*|vagin\w*)\b", re.I),
    "ara": re.compile("(?<![\u0621-\u0652])(?:و?(?:ال)?(?:كس|طيز|زب|شرموط\\S*|عاهر\\S*|قحب\\S*|منيوك|نيك|قضيب\\S*|مهبل\\S*|إباحي\\S*|اغتصاب\\S*|انتحار\\S*|استمناء)|"
                      "[يتأن]?(?:اغتصب|غتصب|انتحر|نتحر)\\S*|(?:[يتأن]?مارس\\S*|ممارسة) الجنس)(?![\u0621-\u0652])"),
    "afr": re.compile(r"\b(kak\w*|gekak|stront\w*|fok\w*|gefok|poes\w*|doos|naai\w*|genaai|hoer\w*|bliksem\w*|donder(?!dag)\w*|moer|"
                      r"kaffer\w*|kaffir\w*|hotnot\w*|piel\w*|drol\w*|neuk\w*|seks\w*|porno\w*|\w*pornografie|verkrag\w*|selfmoord\w*)\b", re.I),
    "apc": re.compile(r"(?<![\u0621-\u064a])(?:[وف]?(?:ال|يا)?)(?:كس\s?(?:ك|ام\w*|أم\w*)|شرموط\w*|منيوك\w*|عرص\w*|زبي?|طيز\w*|نيك|خرا|قحب\w*)(?![\u0621-\u0652])"),
    "jpn": re.compile(r"くそ|クソ|糞|ちくしょう|畜生|ぶっ殺|殺すぞ|てめえ|死ね"),
    "kor": re.compile(r"씨발|시발|개새끼|병신|좆|존나|지랄|썅|미친놈|미친년"),
}
_BAD_IDS = {}


def word_ok(code, word):
    """Rude words are not taught as vocabulary (Korean 개새끼, glossed 'puppy', is an insult)."""
    r = RUDE.get(code)
    return not (r and r.search(word))


POOL = 1.6   # builders rank this many times the deck size, then keep words that have an example sentence


def finalize(entries, size):
    """Keep the most frequent words that have an example sentence (the product promises one per card),
    topping up with sentence-less words only if there are not enough; renumber ranks and rank tags."""
    with_s = [e for e in entries if e.get("cloze")]
    without = [e for e in entries if not e.get("cloze")]
    keep = with_s[:size] + without[:max(0, size - len(with_s))]
    keep.sort(key=lambda e: e["rank"])
    for i, e in enumerate(keep, 1):
        e["rank"] = i
        e["tags"] = [f"tier_{(i - 1) // 500 + 1}"] + [t for t in e.get("tags", []) if not t.startswith(("rank_", "tier_"))]
    return keep


def blocked_ids(code):
    """overrides/bad_sentences.tsv: language code, Tatoeba sentence id (or the exact sentence text), reason. Sentences found wrong in review."""
    if not _BAD_IDS:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", "bad_sentences.tsv")
        _BAD_IDS["_"] = set()
        if os.path.exists(path):
            for line in open(path, encoding="utf-8"):
                p = line.rstrip("\n").split("\t")
                if len(p) >= 2 and not line.startswith("#"):
                    _BAD_IDS.setdefault(p[0], set()).add(p[1])
    return _BAD_IDS.get(code, set())


def sentence_ok(code, pair):
    bad = blocked_ids(code)
    if pair["id"] in bad or pair["text"].strip() in bad or RUDE_EN.search(pair["en"]):
        return False
    r = RUDE.get(code)
    return not (r and r.search(pair["text"]))


def inside_longer_han_word(text, a, b, vocab, maxlen=4):
    """True if text[a:b] sits inside a longer dictionary word, e.g. 忙 in 幫忙 or 面對 in 面對面."""
    for k in range(max(0, b - maxlen), a + 1):
        for l in range(b, min(len(text), k + maxlen) + 1):
            if (k, l) != (a, b) and text[k:l] in vocab:
                return True
    return False


# ------------------------------------------------------------------ note type
import brand

FIELDS = ["Word", "Reading", "POS", "Meaning", "Sentence", "SentenceCloze", "SentenceEnglish",
          "WordAudio", "SentenceAudio", "Rank", "Credits", "WrapClass", "Lang", "WriteCard", "Brand"]

WRAP = '<div class="{{WrapClass}}" lang="{{Lang}}">'
BACK = """<div class="reading">{{Reading}}</div>{{WordAudio}}
{{#POS}}<div class="pos">{{POS}}</div>{{/POS}}
<div class="meaning">{{Meaning}}</div>
{{#Sentence}}<div class="sent t">{{Sentence}}</div><div class="sent-en">{{SentenceEnglish}}</div>{{SentenceAudio}}{{/Sentence}}
<div class="credit">#{{Rank}} - {{Credits}}</div>""" + brand.FOOTER


def make_model():
    """One note type shared by every Cloze Enough deck. The script template is a CSS class (WrapClass);
    the Write card only exists for notes whose WriteCard field is filled (Han and Japanese templates)."""
    return genanki.Model(
        stable_id("model", "cloze-enough-vocab", "v1"),
        f"{brand.NAME}: Vocab",
        fields=[{"name": n} for n in FIELDS],
        templates=[
            {"name": "1 Recognise",
             "qfmt": WRAP + '<div class="word t">{{Word}}</div><div class="hint">What does it mean?</div>' + brand.FOOTER + "</div>",
             "afmt": WRAP + '<div class="word t">{{Word}}</div><hr id="answer">' + BACK + "</div>"},
            {"name": "2 Cloze",
             "qfmt": '{{#SentenceCloze}}' + WRAP + '<div class="sent t">{{SentenceCloze}}</div>'
                     '<div class="sent-en">{{SentenceEnglish}}</div><div class="hint">Which word is missing?</div>' + brand.FOOTER + '</div>{{/SentenceCloze}}',
             "afmt": WRAP + '<div class="word t">{{Word}}</div><hr id="answer">' + BACK + "</div>"},
            {"name": "3 Write",
             "qfmt": '{{#WriteCard}}' + WRAP + '<div class="reading" style="font-size:30px;margin-top:24px">{{Reading}}</div>'
                     '<div class="meaning">{{Meaning}}</div>{{#SentenceCloze}}<div class="sent t">{{SentenceCloze}}</div>{{/SentenceCloze}}'
                     '<div class="hint">Write it by hand, then check</div>' + brand.FOOTER + '</div>{{/WriteCard}}',
             "afmt": WRAP + '<div class="word t">{{Word}}</div><hr id="answer">' + BACK + "</div>"},
        ],
        css=brand.CSS, sort_field_index=FIELDS.index("Rank"),
    )


INFO_MODEL = genanki.Model(
    stable_id("model", "cloze-enough-about", "v1"), f"{brand.NAME}: About",
    fields=[{"name": "Title"}, {"name": "Body"}, {"name": "Brand"}],
    templates=[{"name": "About", "qfmt": '<div class="about"><h2>{{Title}}</h2></div>' + brand.FOOTER,
                "afmt": '<div class="about"><h2>{{Title}}</h2><hr id="answer">{{Body}}</div>' + brand.FOOTER}],
    css=brand.CSS)


class GuidNote(genanki.Note):
    def __init__(self, key, **kw):
        super().__init__(**kw)
        self._key = key

    @property
    def guid(self):
        return genanki.guid_for("cloze-enough", self._key)


# ------------------------------------------------------------------ script cards
def load_script_cards(code):
    """script_cards/<code>.tsv: symbol, reading, type (letter, vowel sign, ...), name and sound, example word,
    example reading, example meaning; one card per row, in study order. The optional header line
    '# title: Persian alphabet' names the subdeck. Written by Cloze Enough. No file, no script subdeck."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "script_cards", f"{code}.tsv")
    title, rows = "Letters and sounds", []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if line.lower().startswith("# title:"):
                title = line.split(":", 1)[1].strip()
            if line.startswith("#") or not line.strip():
                continue
            rows.append((line.rstrip("\n").split("\t") + [""] * 7)[:7])
    return title, rows


def script_deck(cfg, model, desc, footer, media):
    """The '00 Script - <title>' subdeck, or None. Same note type as the word cards, Recognise card only (no cloze
    sentence). Ranks run -n..-1, so the letters come before word 1 wherever cards are sorted by rank."""
    code = cfg["code"]
    title, rows = load_script_cards(code)
    if not rows:
        return None
    deck = genanki.Deck(stable_id("deck", code, "script"), f"{cfg['title']}::00 Script - {title}", description=desc)
    recordings = load_commons_audio(code)
    for i, (symbol, reading, kind, sound, ex, ex_reading, ex_meaning) in enumerate(rows):
        audio = ""
        if recordings.get(ex):
            src = recordings[ex][0]["path"]
            fn = f"ce_{code}_x_{i + 1:03d}" + os.path.splitext(src)[1]
            media.append((src, fn)); audio = f"[sound:{fn}]"
        n = GuidNote(f"{code}|script|{symbol}", model=model, fields=[
            esc(symbol), esc(reading), esc(kind), esc(sound), esc(ex), "",
            esc(" - ".join(x for x in (ex_reading, ex_meaning) if x)),
            audio, "", str(i - len(rows)), "", brand.TEMPLATES[cfg["template"]]["cls"] + " s-script",
            cfg.get("bcp47", ""), "", footer], tags=["script"])
        n.due = i + 1
        deck.add_note(n)
    return deck


def script_audio_people(code):
    """Credits for the recordings used on the script cards."""
    recordings = load_commons_audio(code)
    used = [recordings[r[4]][0] for r in load_script_cards(code)[1] if recordings.get(r[4])]
    return [(a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}") for a in used]


# ------------------------------------------------------------------ build
def build_deck(cfg, entries, credits_html, credits_txt):
    """entries: list of dicts with keys word, reading, pos, meaning, sentence(html), cloze(html), sentence_en,
    word_audio(dict|None), sent_audio(dict|None), rank, credit, key, tags."""
    code, name = cfg["code"], cfg["name"]
    title = cfg["title"]
    model = make_model()
    bf = brand.brand_footer_value()
    tpl = brand.TEMPLATES[cfg["template"]]
    media = []
    desc = (f"<b>{esc(title)}</b> - version {brand.VERSION}<br>Open <i>00 About and credits</i> for sources and licence."
            + (f"<br>More decks: {brand.store_link_html()}" if brand.STORE_URL else ""))
    info_deck = genanki.Deck(stable_id("deck", code, "info"), f"{title}::00 About and credits", description=desc)
    info_deck.add_note(genanki.Note(model=INFO_MODEL, fields=[f"About this deck", credits_html, bf],
                                    guid=genanki.guid_for("cloze-enough", code, "about")))
    # words are grouped by frequency: Tier 1 holds the 500 most common words, Tier 2 the next 500, and so on
    per = cfg.get("tier_size", 500)
    tiers = {}
    for e in entries:
        b = (e["rank"] - 1) // per
        if b not in tiers:
            lo, hi = b * per + 1, (b + 1) * per
            label = " (most common)" if b == 0 else ""
            tiers[b] = genanki.Deck(stable_id("deck", code, f"tier{b}"),
                                    f"{title}::Tier {b + 1} - Words {lo}-{hi}{label}", description=desc)
        wa = sa = ""
        if e.get("word_audio"):
            fn = f"ce_{code}_w_{e['rank']:05d}" + os.path.splitext(e["word_audio"]["path"])[1]
            media.append((e["word_audio"]["path"], fn)); wa = f"[sound:{fn}]"
        if e.get("sent_audio"):
            fn = f"ce_{code}_s_{e['rank']:05d}.mp3"
            media.append((e["sent_audio"]["path"], fn)); sa = f"[sound:{fn}]"
        n = GuidNote(f"{code}|{e['key']}", model=model, fields=[
            esc(e["word"]), esc(e.get("reading", "")), esc(e.get("pos", "")), esc(e["meaning"]),
            e.get("sentence", ""), e.get("cloze", ""), esc(e.get("sentence_en", "")),
            wa, sa, str(e["rank"]), esc(e.get("credit", "")), tpl["cls"], cfg.get("bcp47", ""),
            "y" if tpl["write_card"] and e.get("write", True) else "", bf],
            tags=e.get("tags", []))
        n.due = e["rank"]          # new cards come in frequency order
        tiers[b].add_note(n)
    script = script_deck(cfg, model, desc, bf, media)
    # copy media under the names used in the notes
    mdir = os.path.join(OUT, code, "media"); os.makedirs(mdir, exist_ok=True)
    files = []
    for src, fn in media:
        dst = os.path.join(mdir, fn)
        if not os.path.exists(dst):
            shutil.copyfile(src, dst)
        files.append(dst)
    pkg = genanki.Package([info_deck] + ([script] if script else []) + [tiers[k] for k in sorted(tiers)])
    pkg.media_files = files
    os.makedirs(os.path.join(OUT, code), exist_ok=True)
    path = os.path.join(OUT, code, cfg["file"])
    pkg.write_to_file(path)
    with open(os.path.join(OUT, code, "CREDITS_AND_LICENCE.txt"), "w", encoding="utf-8") as f:
        f.write(credits_txt)
    return path


def qa_report(cfg, entries, extra=None):
    code = cfg["code"]
    n = len(entries)
    c = collections.Counter()
    words = collections.Counter(e["key"] for e in entries)
    issues = []
    for e in entries:
        c["sentence"] += bool(e.get("cloze"))
        c["word_audio"] += bool(e.get("word_audio"))
        c["sent_audio"] += bool(e.get("sent_audio"))
        c["reading"] += bool(e.get("reading"))
        if len(e["meaning"]) > 90:
            issues.append(f"long meaning: {e['word']}: {e['meaning']}")
        if not e["meaning"].strip():
            issues.append(f"missing meaning: {e['word']}")
    dup = [k for k, v in words.items() if v > 1]
    rep = {"language": cfg["name"], "notes": n, "with_sentence": c["sentence"], "with_word_audio": c["word_audio"],
           "with_sentence_audio": c["sent_audio"], "with_reading": c["reading"], "duplicates": dup[:20],
           "issues_sample": issues[:40], "issue_count": len(issues)}
    if extra:
        rep.update(extra)
    d = os.path.join(OUT, code)
    os.makedirs(d, exist_ok=True)
    json.dump(rep, open(f"{d}/qa_report.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # review sample for a native speaker: 50 random notes, stable seed
    rnd = random.Random(42)
    sample = rnd.sample(entries, min(50, n))
    with open(f"{d}/native_review_sample.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Word", "Reading", "Meaning", "Example sentence", "English", "OK? (Y/N)", "Correction / comment"])
        for e in sorted(sample, key=lambda e: e["rank"]):
            w.writerow([e["rank"], e["word"], e.get("reading", ""), e["meaning"],
                        re.sub(r"<[^>]+>", "", e.get("sentence", "")), e.get("sentence_en", ""), "", ""])
    # full list for reference
    with open(f"{d}/word_list.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Rank", "Word", "Reading", "POS", "Meaning", "Sentence", "English", "Word audio", "Sentence audio"])
        for e in entries:
            w.writerow([e["rank"], e["word"], e.get("reading", ""), e.get("pos", ""), e["meaning"],
                        re.sub(r"<[^>]+>", "", e.get("sentence", "")), e.get("sentence_en", ""),
                        "yes" if e.get("word_audio") else "", "yes" if e.get("sent_audio") else ""])
    return rep


def credits_block(cfg, sources, audio_people):
    """sources: list of (name, url, licence, what). audio_people: list of (who, licence, where)."""
    lic = cfg.get("deck_licence", "CC BY-SA 4.0")
    store_h = f"<p>Find more decks at {brand.store_link_html()}.</p>" if brand.STORE_URL else ""
    store_t = [f"More decks: {brand.STORE_URL}"] if brand.STORE_URL else []
    lines_h = [f"<p><b>{esc(cfg['title'])}</b> (version {brand.VERSION}) by {brand.NAME}. This deck is licensed under "
               f"<a href='https://creativecommons.org/licenses/by-sa/4.0/'>{lic}</a>. You may share and adapt it, "
               f"including commercially, if you give credit and share your changes under the same licence.</p>",
               "<p>Changes made: entries were selected, shortened, reformatted and combined from the sources below; "
               "example sentences were matched to words automatically.</p><p><b>Sources</b></p><ul>"]
    lines_t = [f"{cfg['title']} (version {brand.VERSION}) by {brand.NAME}"] + store_t + [ f"Licence: {lic} (https://creativecommons.org/licenses/by-sa/4.0/)",
               "You may share and adapt this deck, including commercially, if you give credit and share your changes under the same licence.",
               "Changes made: entries were selected, shortened, reformatted and combined from the sources below; example sentences were matched to words automatically.",
               "", "SOURCES"]
    for n, url, l, what in sources:
        lines_h.append(f"<li>{esc(what)}: <a href='{url}'>{esc(n)}</a> ({esc(l)})</li>")
        lines_t.append(f"- {what}: {n} <{url}> ({l})")
    lines_h.append("</ul>")
    if audio_people:
        lines_h.append("<p><b>Audio recordings</b></p><ul>")
        lines_t += ["", "AUDIO RECORDINGS"]
        for who, l, where in audio_people:
            lines_h.append(f"<li>{esc(who)} ({esc(l)}), {esc(where)}</li>")
            lines_t.append(f"- {who} ({l}), {where}")
        lines_h.append("</ul>")
    note = cfg.get("sentence_note", "each card shows the Tatoeba sentence number and contributor.")
    lines_h.append(f"<p>Example sentences: {esc(note)} "
                   "Meanings of some very common grammar words were written by Cloze Enough (tagged meaning_edited).</p>" + store_h)
    lines_t += ["", f"Example sentences: {note}",
                "Meanings of some very common grammar words were written by Cloze Enough (tagged meaning_edited)."]
    return "".join(lines_h), "\n".join(lines_t) + "\n"


# ------------------------------------------------------------------ hand-written meanings
def load_overrides(code):
    """overrides/<code>.tsv: word<TAB>meaning<TAB>pos<TAB>reading (pos and reading optional). Used for very common grammar words where dictionaries
    list rare senses first. These meanings are written by Cloze Enough (part of the CC BY-SA deck)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", f"{code}.tsv")
    out = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if line.startswith("#") or not line.strip():
                continue
            p = line.rstrip("\n").split("\t")
            out[p[0]] = (p[1], p[2] if len(p) > 2 else "", p[3] if len(p) > 3 else "")
    return out


def apply_overrides(code, entries):
    ov = load_overrides(code)
    n = 0
    for e in entries:
        if e["word"] in ov:
            e["meaning"], pos, reading = ov[e["word"]]
            if pos and not e.get("pos", "").startswith(pos + " ("):     # keep a builder's note: 'verb (also: membaca)'
                e["pos"] = pos
            if reading:                      # optional 4th column: corrected reading
                e["reading"] = reading
            if "meaning_edited" not in e.setdefault("tags", []):
                e["tags"].append("meaning_edited")
            n += 1
    return n


# ------------------------------------------------------------------ meanings
FILLER = {"to", "the", "a", "an", "or", "sb", "sth", "etc", "e", "g", "eg", "something", "someone", "one's", "oneself"}
SKIP_SENSE = re.compile(r"(name of the .*letter|the letter |^letter |only used in|romanization of|misspelling|"
                        r"abbreviation of|initialism of|surname|given name|alternative (form|spelling) of|"
                        r"a derogatory way|phonetic |unhamzated |\b(?:ligatured|inflected|plural|conjugated|imperative|participle|"
                        r"infinitive|gerund|contemplative|progressive|completed|aspect|mood|tense) (?:form |mood |aspect )?of )", re.I)


# irregular English forms, so "Il est ici" (He is here) supports the gloss "to be"
EN_BASE = {"is": "be", "are": "be", "was": "be", "were": "be", "am": "be", "been": "be", "being": "be",
           "has": "have", "had": "have", "having": "have", "does": "do", "did": "do", "done": "do",
           "went": "go", "gone": "go", "goes": "go", "made": "make", "said": "say", "says": "say", "got": "get",
           "came": "come", "saw": "see", "seen": "see", "knew": "know", "known": "know", "took": "take",
           "taken": "take", "gave": "give", "given": "give", "thought": "think", "told": "tell", "felt": "feel",
           "could": "can", "would": "will", "i'm": "be", "it's": "be", "he's": "be", "she's": "be",
           "you're": "be", "we're": "be", "they're": "be", "that's": "be", "isn't": "be", "wasn't": "be",
           "don't": "do", "doesn't": "do", "didn't": "do", "can't": "can", "won't": "will"}


def words_of(text):
    return [EN_BASE.get(w, w) for w in re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower().replace("’", "'"))
            if w not in FILLER]


class EnglishStats:
    """How often each English word appears in all translations for a language, to measure 'lift'."""
    def __init__(self, pairs):
        self.n = max(1, len(pairs))
        self.df = collections.Counter()
        for p in pairs:
            self.df.update(set(words_of(p["en"])))

    def profile(self, pairs_for_word, limit=300):
        """Word -> how much more often it appears in translations of sentences with this word than overall."""
        sample = pairs_for_word[:limit]
        if not sample:
            return {}
        local = collections.Counter()
        for p in sample:
            local.update(set(words_of(p["en"])))
        k = len(sample)
        return {w: c / k - self.df[w] / self.n for w, c in local.items()}


def english_profile(pairs_for_word, stats=None):
    return stats.profile(pairs_for_word) if stats else {}


def gloss_score(gloss, prof):
    best = 0.0
    for w in words_of(re.sub(r"\([^)]*\)", "", gloss)) or words_of(gloss):
        for v in (w, w.rstrip("s"), w + "s", w[:-1] if w.endswith("e") else w + "e", w + "ed", w + "ing"):
            best = max(best, prof.get(v, 0.0))
    return best


def shorten(g, limit=45):
    g = re.sub(r"\s*\([^)]{25,}\)", "", g).strip(" ;,.")
    if len(g) > 2 and g[0] in "\"“" and g[-1] in "\"”":    # Italian tuoi: '"your parents"'
        g = g[1:-1].strip()
    if len(g) > limit:
        for sep in ("; ", ", ", " – ", " - "):
            i = g.find(sep, 12)
            if 0 < i <= limit + 10:
                return g[:i]
        g = g[:limit].rsplit(" ", 1)[0] + "…"
    return g


USAGE_NOTE = re.compile(r"(?i)used\b")


def best_meaning(gloss_groups, prof, max_senses=2, max_len=70):
    """gloss_groups: list of lists of glosses (one list per dictionary entry, in dictionary order).
    Picks the entry whose senses best match how the word is actually translated in example sentences
    (dictionary order breaks ties), then its best senses. Returns (meaning, index of chosen entry)."""
    groups = [[g for g in gl if g and not SKIP_SENSE.search(g)] for gl in gloss_groups]
    if not any(groups):
        return "", -1
    scored = [(max(gloss_score(g, prof) for g in gl) + 0.03 / (i + 1), i) for i, gl in enumerate(groups) if gl]
    idx = max(scored)[1]
    gl = groups[idx]
    order = sorted(range(len(gl)), key=lambda i: -(gloss_score(gl[i], prof) + 0.02 / (i + 1)))
    out, seen = [], set()
    first = gloss_score(gl[order[0]], prof)
    for i in order:
        s = shorten(gl[i])
        ws = set(words_of(s))
        if not s or (ws and ws <= seen):
            continue
        if out and first > 0 and gloss_score(gl[i], prof) <= 0:
            continue    # a second sense the translations never show (яйце 'egg; testicles', бовдур 'fool; chimney')
        out.append(s)
        seen |= ws
        if len(out) >= max_senses:
            break
    parts, low = [], set()
    for part in "; ".join(out).split("; "):     # 'to be good; great' + 'to be good; nice' -> no repeated part
        if parts and USAGE_NOTE.match(part.strip()):
            continue    # 'sister; nun; used particularly', 'there; used to reference another topic': a usage note, not a meaning
        if part.strip().lower() not in low:
            parts.append(part)
            low.add(part.strip().lower())
    m = tidy("; ".join(parts))
    return (m if len(m) <= max_len else tidy(out[0])), idx


def tidy(m):
    """Drop brackets left open or empty by gloss clean-up: 'decision (; to decide' -> 'decision; to decide'."""
    m = re.sub(r"\(\s*\)", "", m)
    while m.count("(") > m.count(")"):
        i = m.rfind("(")
        m = m[:i].rstrip() + m[i + 1:] if i >= 0 else m
    while m.count(")") > m.count("("):
        i = m.find(")")
        m = m[:i] + m[i + 1:]
    m = re.sub(r"\s+;", ";", re.sub(r"\s{2,}", " ", m))
    return m.strip(" ;,")
