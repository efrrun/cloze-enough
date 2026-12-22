"""Levantine Arabic (urban Palestinian and Jordanian): 2,000 words from a hand-checked word file, audio from Wikimedia Commons.

Tatoeba has only a few hundred Levantine sentences, so the words, meanings, readings and sentences were chosen and
checked by hand into overrides/apc_words.tsv. The sentences come from Maknuune (written by its Palestinian authors, translated
for this deck), English Wiktionary and Tatoeba. Words are ranked by how often they and their inflected forms occur in
those sentences and in a corpus of Levantine web comments, and by whether GATITOS lists them as basic vocabulary.
The file holds the whole deck and this repo is public, so it is not committed."""
import collections, csv, gzip, json, os, re, unicodedata
import brand
from arabic import fold, roman
from common import DATA, blocked_ids, esc, finalize, load_commons_audio, sentence_ok, word_ok

CFG = {"code": "apc", "name": "Levantine Arabic", "title": brand.deck_title("Levantine Arabic", "Core 2000"),
       "file": brand.file_name("Levantine Arabic", "Core 2000"), "template": "Right-to-left", "bcp47": "apc", "size": 2000,
       "sentence_note": "each card names the source of its sentence. Maknuune has no translations, so Cloze Enough wrote "
                        "the English for those. Levantine Arabic has no fixed spelling, so sentences keep the spelling "
                        "of their source."}
WORDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", "apc_words.tsv")
COLUMNS = ["word", "reading", "pos", "meaning", "count", "sentence", "english", "sid", "credit"]


def load_words():
    if not os.path.exists(WORDS):
        raise FileNotFoundError(f"{WORDS} is missing. It holds the whole deck, so it is not in the public repo.")
    with open(WORDS, encoding="utf-8") as f:
        lines = [unicodedata.normalize("NFC", x) for x in f if x.strip() and not x.startswith("#")]
    return list(csv.DictReader(lines, fieldnames=COLUMNS, delimiter="\t", quoting=csv.QUOTE_NONE))


def sound(reading):
    """A reading without what differs between ways of writing the same sound: stress, a catch in the throat at the start,
    short e / i and o / u."""
    r = re.sub("[\u0300\u0301]", "", unicodedata.normalize("NFD", reading.split(" / ")[0]))
    return unicodedata.normalize("NFC", r).lstrip("'").replace("-", "").replace("e", "i").replace("o", "u")


def recorded_words():
    """{file name: {(word key, sound)}} from Wiktionary, because one spelling can be several words:
    علم is ʿilm 'knowledge', ʿalam 'flag' and ʿallam 'to teach'."""
    out = collections.defaultdict(set)
    with gzip.open(os.path.join(DATA, "wiktionary", "apc.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            rd = next((x["form"] for x in e.get("forms", []) if "romanization" in x.get("tags", [])), "")
            for s in e.get("sounds", []):
                if s.get("audio") and rd:
                    out[s["audio"]].add((fold(e["word"]), sound(roman(rd))))
    return out


def spoken(file):
    """The word a recording is named after: 'LL-Q55633582 (ajp)-Name-كلب.wav' -> كلب"""
    return fold(re.split(r"[-.]", file.replace("_", " "))[-2])


def build():
    code, cfg = "apc", CFG
    recordings, words_of, blocked, out = collections.defaultdict(list), recorded_words(), blocked_ids(code), []
    for files in load_commons_audio(code).values():
        for a in files:
            for word in words_of.get(a["file"].replace("_", " "), ()):
                if spoken(a["file"]) == word[0]:
                    recordings[word].append(a)
    seen = collections.Counter()
    for rank, r in enumerate(load_words(), 1):
        if not word_ok(code, r["word"]):
            continue
        k = f"{r['word']} {r['reading']} {r['pos']}"
        seen[k] += 1                                                  # جوز jōz is 'husband' and 'walnuts'
        e = {"word": r["word"], "key": k + f" {seen[k]}" * (seen[k] > 1), "reading": r["reading"], "pos": r["pos"],
             "meaning": r["meaning"], "rank": rank, "count": float(r["count"]), "tags": [r["pos"]]}
        plain = re.sub(r"[\[\]]", "", r["sentence"])
        if r["sid"] not in blocked and sentence_ok(code, {"id": r["sid"], "text": plain, "en": r["english"]}):
            before, word, after = re.split(r"[\[\]]", r["sentence"])          # the card's word is in [ ]
            e["sentence"] = f"{esc(before)}<b>{esc(word)}</b>{esc(after)}"
            e["cloze"] = f'{esc(before)}<span class="blank">{"_" * max(3, len(word))}</span>{esc(after)}'
            e["sentence_en"], e["credit"], e["sid"] = r["english"], r["credit"], r["sid"]
        found = recordings.get((fold(r["word"]), sound(r["reading"])))
        if found:
            e["word_audio"] = found[0]
        out.append(e)
    out = finalize(out, cfg["size"])
    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)      # so that recordings of the deck's words come first
    with open(os.path.join(DATA, "wanted", "apc.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(e["word"] for e in out) + "\n")

    sources = [
        ("Maknuune, an open Palestinian Arabic lexicon (S. Dibas, C. Khairallah, N. Habash et al., 2022)",
         "https://github.com/CAMeL-Lab/maknuune_lexicon", "CC BY-SA 4.0",
         "Word frequencies, most of the example sentences (translated by Cloze Enough), help with words and meanings"),
        ("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
         "Help with word forms and meanings, and example sentences with translations"),
        ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies, example sentences and translations"),
        ("Arabic Dialects corpus, Levantine part (M. El-Haj, P. Rayson, M. Aboelezz, 2018)",
         "https://huggingface.co/datasets/drelhaj/Arabic-Dialects", "CC BY 4.0", "Word frequencies"),
        ("GATITOS, Google (A. Jones et al., 2023)", "https://huggingface.co/datasets/google/smol", "CC BY 4.0",
         "Choice of basic words"),
    ]
    people = {(a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}")
              for a in (e.get("word_audio") for e in out) if a}
    return cfg, out, sources, sorted(people)
