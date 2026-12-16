"""static/apkg.js, the in-browser .apkg reader, run under Node on a small made-up deck.

Real decks can't be used here (the repo is public and they're paid content), so this
builds one the way genanki does: collection.anki2 in a stored zip with a media map.
One note has a field long enough to spill onto SQLite overflow pages.
"""
import json
import shutil
import sqlite3
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
FIELDS = ["Word", "Reading", "POS", "Meaning", "Sentence", "SentenceCloze", "SentenceEnglish",
          "WordAudio", "SentenceAudio", "Rank", "Credits", "WrapClass", "Lang", "WriteCard", "Brand"]


def make_apkg(path: Path, compress: int) -> dict:
    db = path.parent / "collection.anki2"
    conn = sqlite3.connect(db)
    conn.executescript("""
        CREATE TABLE col (id integer primary key, crt integer not null, mod integer not null, models text not null);
        CREATE TABLE notes (id integer primary key, guid text not null, mid integer not null, mod integer not null,
                            usn integer not null, tags text not null, flds text not null, sfld integer not null,
                            csum integer not null, flags integer not null, data text not null);
        CREATE TABLE cards (id integer primary key, nid integer not null, did integer not null, ord integer not null);
    """)
    models = {"1607392319": {"id": 1607392319, "name": "Cloze Enough: Vocab",
                             "flds": [{"name": n, "ord": i} for i, n in enumerate(FIELDS)]},
              "42": {"id": 42, "name": "Cloze Enough: About", "flds": [{"name": "Title", "ord": 0}]}}
    conn.execute("INSERT INTO col VALUES (1, 0, 0, ?)", (json.dumps(models),))
    long_meaning = "a very long meaning; " * 600  # about 12 KB: several overflow pages
    notes = [
        (1700000000001, "g&1", ["猫", "maau1", "noun", "cat", "我隻<b>猫</b>好細。", "", "My cat is small.",
                                "[sound:w1.mp3]", "[sound:s1.mp3]", "1", "Tatoeba #1 (x)", "s-han", "zh-HK", "y", "b"]),
        (1700000000002, "g2", ["caf&#xe9;", "", "", long_meaning, "Un <b>caf&#233;</b> &amp; <i>un</i> th&#233;&nbsp;!",
                               "", "A coffee &lt;and&gt; a tea.", "", "[sound:missing.mp3]", "2", "", "s-latn", "fr", "", "b"]),
    ]
    for nid, guid, flds in notes:
        conn.execute("INSERT INTO notes VALUES (?, ?, 1607392319, 0, 0, '', ?, 0, 0, 0, '')",
                     (nid, guid, "\x1f".join(flds)))
    conn.execute("INSERT INTO notes VALUES (5, 'about', 42, 0, 0, '', 'About', 0, 0, 0, '')")
    for cid, (nid, ord_) in enumerate([(1700000000001, 0), (1700000000001, 1), (1700000000001, 2),
                                       (1700000000002, 0), (1700000000002, 1), (5, 0)], start=1):
        conn.execute("INSERT INTO cards VALUES (?, ?, 1, ?)", (cid, nid, ord_))
    conn.commit()
    conn.close()
    audio = {"w1.mp3": b"ID3word" * 50, "s1.mp3": b"ID3sentence" * 80}
    with zipfile.ZipFile(path, "w", compress) as z:
        z.write(db, "collection.anki2")
        z.writestr("media", json.dumps({"0": "w1.mp3", "1": "s1.mp3"}))
        z.writestr("0", audio["w1.mp3"])
        z.writestr("1", audio["s1.mp3"])
    return {"long_meaning": long_meaning.strip(), "audio": audio}


SCRIPT = """
const fs = require('fs');
const A = require(process.argv[1]);
(async () => {
  const d = await A.openApkg(new Blob([fs.readFileSync(process.argv[2])]));
  const audio = {};
  for (const n of ['w1.mp3', 's1.mp3']) audio[n] = Buffer.from(await (await d.mediaBlob(n)).arrayBuffer()).toString('latin1');
  console.log(JSON.stringify({notes: d.notes, ids: Object.keys(d.cards).sort(), audio,
                              type: (await d.mediaBlob('w1.mp3')).type, tmpl: d.card('g&1/1').template}));
})().catch(e => { console.error(e); process.exit(1); });
"""


@pytest.mark.skipif(NODE is None, reason="needs Node")
@pytest.mark.parametrize("compress", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_apkg_reader(tmp_path, compress):
    apkg = tmp_path / "deck.apkg"
    made = make_apkg(apkg, compress)
    out = subprocess.run([NODE, "-e", SCRIPT, str(ROOT / "static" / "apkg.js"), str(apkg)],
                         capture_output=True, text=True, timeout=60, check=True)
    got = json.loads(out.stdout)
    assert got["ids"] == ["g&1/0", "g&1/1", "g&1/2", "g2/0", "g2/1"]  # the About note is left out
    assert got["tmpl"] == 1
    cat, cafe = sorted(got["notes"], key=lambda n: n["rank"])
    assert cat["word"] == "猫" and cat["sentence"] == "我隻<b>猫</b>好細。" and cat["lang"] == "zh-HK"
    assert cat["word_audio"] == "w1.mp3" and cat["sentence_audio"] == "s1.mp3" and cat["reading"] == "maau1"
    # Entities decoded, tags other than <b> stripped, missing media dropped, overflow pages followed.
    assert cafe["word"] == "café" and cafe["sentence"] == "Un <b>café</b> & un thé\u00a0!"
    assert cafe["english"] == "A coffee <and> a tea."
    assert cafe["sentence_audio"] is None and cafe["meaning"] == made["long_meaning"]
    assert {k: v.encode("latin1") for k, v in got["audio"].items()} == made["audio"]
    assert got["type"] == "audio/mpeg"
