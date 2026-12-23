"""The sources table on deck and study pages (scripts/make_credits.py, templates/_credits.html)."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("make_credits", ROOT / "scripts" / "make_credits.py")
make_credits = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_credits)

CREDITS = """Cloze Enough: Testish - Core 2000 (version 1.0) by Cloze Enough
Licence: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/)

SOURCES
- Meanings, parts of speech and IPA: English Wiktionary <https://kaikki.org> (CC BY-SA 4.0)
- Word frequencies, example sentences and translations: Tatoeba <https://tatoeba.org> (CC BY 2.0 FR)
- Tone marks: Tone Project <https://example.org/tones> (CC0)

AUDIO RECORDINGS
- Speaker: Ann Recorder: Ann (CC0), Wikimedia Commons, File:LL-secretword (x).wav
- ann (CC BY 2.0 fr), Wikimedia Commons, File:Te-other.ogg
- Speaker: Bo Recorder: <i>Cy</i> (CC BY-SA 4.0), Wikimedia Commons, File:Te-third.ogg
- Unknown (Public domain), Wikimedia Commons, File:Te-fourth.ogg
- reader1 (CC BY 4.0), sentence recordings on Tatoeba

Meanings of some very common grammar words were written by Cloze Enough (tagged meaning_edited).
"""


def test_credits_file_is_read_into_rows_and_people():
    data = make_credits.parse(CREDITS)
    assert [r["part"] for r in data["rows"]] == [
        "Word choice and order", "Meanings", "Parts of speech", "Pronunciation (IPA)",
        "Example sentences and translations", "Tone marks"]  # an unfamiliar source keeps its own row
    assert data["own_meanings"]
    words = data["word_audio"]
    assert words["count"] == 4
    assert [(p["name"], p["count"]) for p in words["people"]] == [
        ("Ann", 2), ("Bo (recorded by <i>Cy</i>)", 1), ("", 1)]
    assert {"name": "CC BY 2.0 FR", "url": "https://creativecommons.org/licenses/by/2.0/fr/"} in words["licences"]
    assert [s["name"] for s in data["sentence_audio"]] == ["reader1"]
    assert "secretword" not in json.dumps(data)  # file names would give away the word list


def test_names_lose_stray_spaces_and_wording():
    assert make_credits.person("Audio sample provided by The Shtooka Project .") == "The Shtooka Project"
    assert make_credits.person("Audio sample provided by The Shtooka Project") == "The Shtooka Project"
    assert make_credits.person("A Goula, Vion Nicolas ( Shtooka Project )") == "A Goula, Vion Nicolas (Shtooka Project)"
    assert make_credits.person("Recorded by Ann") == "Ann"
    assert make_credits.person("recorded by myself using Zoom H2 Recorder") == ""  # names nobody
    assert make_credits.person("recorded myself") == ""
    assert make_credits.person("Ann (Wikimedia Commons user)") == "Ann"


def test_unreadable_lines_stop_the_script():
    with pytest.raises(ValueError):
        make_credits.parse(CREDITS.replace("<https://kaikki.org>", ""))
    with pytest.raises(ValueError):
        make_credits.parse(CREDITS.replace("sentence recordings on Tatoeba", "somewhere else"))


def test_every_catalog_deck_has_credits():
    slugs = [p["slug"] for p in json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))["products"]]
    for slug in slugs:
        path = ROOT / "credits" / f"{slug}.json"
        assert path.is_file(), f"run scripts/make_credits.py for {slug}"
        parts = [r["part"] for r in json.loads(path.read_text(encoding="utf-8"))["rows"]]
        assert {"Word choice and order", "Meanings", "Example sentences and translations"} <= set(parts)


def test_table_on_deck_and_study_pages(client, tmp_path, monkeypatch):
    folder = tmp_path / "credits"
    folder.mkdir()
    (folder / "test-deck.json").write_text(json.dumps(make_credits.parse(CREDITS)))
    monkeypatch.setenv("CREDITS_DIR", str(folder))
    for mod in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    from fastapi.testclient import TestClient
    import app.main as main
    c = TestClient(main.app)
    for path in ("/decks/test-deck", "/study/test-deck", "/decks/test-deck/credits"):
        page = c.get(path).text
        assert 'class="credits"' in page and "https://kaikki.org" in page, path
        assert "4 recordings" in page and "Author not named: 1" in page and "read by reader1" in page
        assert "&lt;i&gt;Cy" in page and "<i>Cy" not in page  # names are escaped
    assert "<html" not in c.get("/decks/test-deck/credits").text  # only the table, for study.js
    # A deck without a credits file shows no empty table
    assert 'id="credits"' not in c.get("/decks/soon-deck").text
    assert c.get("/decks/soon-deck/credits").status_code == 404
