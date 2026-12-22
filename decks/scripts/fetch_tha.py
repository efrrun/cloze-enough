"""Extra openly licensed Thai-English sentences: Tatoeba has under 7,000 Thai sentences, too few for 2,000 words.

Writes <CLOZE_FETCH_OUT>/thai/sentences.tsv (id, source, text, English, credit) from scb-mt-en-th-2020, by VISTEC-depa
AI Research Institute of Thailand and Siam Commercial Bank (CC BY-SA 4.0). Only the parts whose English also has an
open licence are used:
  - Taskmaster-1 dialogues by Google (English CC BY 4.0)
  - Mozilla Common Voice sentences (CC0)
  - product reviews written by a language model, translated by people
  - Wikipedia sentences (CC BY-SA), for word frequencies only
Its web-crawled, news, government and text-message parts are left out.
Called by fetch_data.py when tha is one of the languages."""
import csv, io, os, re, zipfile

URL = "https://github.com/vistec-AI/dataset-releases/releases/download/scb-mt-en-th-2020_v1.0/scb-mt-en-th-2020.zip"
PARTS = [("tm", "talk", "task_master_1", "Taskmaster-1 / SCB-MT"),
         ("cv", "voice", "mozilla_common_voice", "Common Voice / SCB-MT"),
         ("gt", "review", "generated_reviews_translator", "SCB-MT review"),
         ("gc", "review", "generated_reviews_crowd", "SCB-MT review"),
         ("wp", "wiki", "wikipedia", "Wikipedia / SCB-MT")]


def clean(s):
    return " ".join(re.sub(r"[\u200b-\u200f\ufeff\u00ad]", "", s.replace("\\n", " ")).split())


def fetch(out, download):
    path = download(URL, f"{out}/_raw/scb-mt-en-th-2020.zip")
    os.makedirs(f"{out}/thai", exist_ok=True)
    n, target = {}, f"{out}/thai/sentences.tsv"
    with zipfile.ZipFile(path) as z, open(target + ".part", "w", encoding="utf-8") as f:
        f.write("id\tsource\ttext\tenglish\tcredit\n")
        for prefix, source, name, label in PARTS:
            seen = set()
            with z.open(f"scb-mt-en-th-2020/{name}.csv") as raw:
                for i, row in enumerate(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", newline="")), 1):
                    th, en = clean(row["th_text"]), clean(row["en_text"])
                    if not th or len(th) > 160 or th in seen:       # long ones are paragraphs, no use as examples
                        continue
                    seen.add(th)
                    f.write("\t".join((f"{prefix}{i}", source, th, en, f"{label} #{i}")) + "\n")
                    n[source] = n.get(source, 0) + 1
    os.replace(target + ".part", target)
    return n
