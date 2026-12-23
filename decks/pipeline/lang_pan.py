"""Punjabi (Eastern, Gurmukhi script): 2,000 words from a hand-checked word file, audio from Wikimedia Commons.

Tatoeba has too little Punjabi to rank words or to give each one a sentence, so the words, meanings, readings and
sentences were chosen and checked by hand into overrides/pan_words.tsv. Words are ranked by how often they and their
inflected forms occur, per million words, in Common Voice (weight 0.5), SMOL (0.34), Global Voices (0.05), FLEURS (0.04),
NTREX-128 (0.03) and Tatoeba (0.01). The file holds the whole deck and this repo is public, so it is not committed."""
import csv, os, re, unicodedata
import brand
from common import DATA, blocked_ids, esc, finalize, load_commons_audio, sentence_ok, word_ok

CFG = {"code": "pan", "name": "Punjabi", "title": brand.deck_title("Punjabi", "Core 2000"),
       "file": brand.file_name("Punjabi", "Core 2000"), "template": "Indic / Brahmic", "bcp47": "pa", "size": 2000,
       "sentence_note": "each card names the source of its sentence. Common Voice has no translations, so Cloze Enough "
                        "wrote the English for those. \"Adapted\" means that the spelling or wording was corrected."}
WORDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "overrides", "pan_words.tsv")
COLUMNS = ["word", "reading", "pos", "meaning", "count", "sentence", "english", "sid", "credit"]
SOURCES = {     # by the letters that start a sentence id
    "cv": ("Mozilla Common Voice, Punjabi sentence collection", "https://github.com/common-voice/common-voice", "CC0 1.0",
           "Word frequencies and example sentences"),
    "s": ("SMOL by Google", "https://huggingface.co/datasets/google/smol", "CC BY 4.0",
          "Word frequencies, example sentences and translations"),
    "fl": ("FLEURS by Google, built on FLoRes-101", "https://huggingface.co/datasets/google/fleurs", "CC BY 4.0",
           "Word frequencies, example sentences and translations"),
    "nt": ("NTREX-128 by Microsoft", "https://github.com/MicrosoftTranslator/NTREX", "CC BY-SA 4.0",
           "Word frequencies, example sentences and translations"),
    "gv": ("Global Voices, collected by CASMACAT and OPUS (J. Tiedemann, 2012)", "https://globalvoices.org", "CC BY 3.0",
           "Word frequencies"),
    "tb": ("Tatoeba", "https://tatoeba.org", "CC BY 2.0 FR", "Word frequencies"),
}


def load_words():
    if not os.path.exists(WORDS):
        raise FileNotFoundError(f"{WORDS} is missing. It holds the whole deck, so it is not in the public repo.")
    with open(WORDS, encoding="utf-8") as f:
        lines = [unicodedata.normalize("NFC", x) for x in f if x.strip() and not x.startswith("#")]
    return list(csv.DictReader(lines, fieldnames=COLUMNS, delimiter="\t", quoting=csv.QUOTE_NONE))


def build():
    code, cfg = "pan", CFG
    w_audio, blocked, out = load_commons_audio(code), blocked_ids(code), []
    for rank, r in enumerate(load_words(), 1):
        if not word_ok(code, r["word"]):
            continue
        e = {"word": r["word"], "key": r["word"], "reading": r["reading"], "pos": r["pos"], "meaning": r["meaning"],
             "rank": rank, "count": float(r["count"]), "tags": [r["pos"]]}
        plain = re.sub(r"[\[\]]", "", r["sentence"])
        if r["sid"] not in blocked and sentence_ok(code, {"id": r["sid"], "text": plain, "en": r["english"]}):
            parts = re.split(r"\[(.+?)\]", r["sentence"])          # the card's word is in [ ], every time it occurs
            e["sentence"] = "".join(f"<b>{esc(x)}</b>" if i % 2 else esc(x) for i, x in enumerate(parts))
            e["cloze"] = "".join('<span class="blank">' + "_" * max(3, len(x)) + "</span>" if i % 2 else esc(x)
                                 for i, x in enumerate(parts))
            e["sentence_en"], e["credit"], e["sid"] = r["english"], r["credit"], r["sid"]
        if w_audio.get(e["word"]):
            e["word_audio"] = w_audio[e["word"]][0]
        out.append(e)
    out = finalize(out, cfg["size"])
    os.makedirs(os.path.join(DATA, "wanted"), exist_ok=True)      # so that recordings of the deck's words come first
    with open(os.path.join(DATA, "wanted", "pan.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(e["word"] for e in out) + "\n")

    sources = [("English Wiktionary, extracted by Wiktextract / kaikki.org", "https://kaikki.org", "CC BY-SA 4.0",
                "Meanings, parts of speech and word forms, checked and mostly rewritten by Cloze Enough"), *SOURCES.values()]
    people = {(a["artist"] or "Unknown", a["licence"], f"Wikimedia Commons, File:{a['file']}")
              for a in (e.get("word_audio") for e in out) if a}
    return cfg, out, sources, sorted(people)
