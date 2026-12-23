"""The deck search on the home page: its matcher (static/deck-search.js, run under Node on the real catalog),
and what the page gives it to search."""
import json
import re
import shutil
import subprocess
from html import unescape
from pathlib import Path

import pytest

from app.catalog import Product

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
DECKS = [Product(**p) for p in json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))["products"]]
# A deck added with no search_terms, as a new catalog entry might be
DECKS.append(Product(slug="x", language="Klingon", product="Core 2000", tagline="", description="", file=""))


def search(*queries: str) -> list[list[str] | None]:
    script = ("const {match} = require(process.argv[1]); const [qs, texts] = JSON.parse(process.argv[2]);"
              "console.log(JSON.stringify(qs.map(q => match(q, texts))));")
    out = subprocess.run([NODE, "-e", script, str(ROOT / "static" / "deck-search.js"),
                          json.dumps([queries, [d.search_text for d in DECKS]])],
                         capture_output=True, text=True, check=True).stdout
    return [r if r is None else [DECKS[i].language for i in r] for r in json.loads(out)]


@pytest.mark.skipif(not NODE, reason="needs Node")
def test_search_finds_decks():
    cases = {
        "korean": ["Korean"], "KOR": ["Korean"], "learn korean": ["Korean"], "korean anki deck": ["Korean"],
        "korean de": ["Korean"], "chinese": ["Cantonese", "Mandarin"], "filipino": ["Tagalog"],
        "espanol": ["Spanish"], "Español": ["Spanish"], "日本語": ["Japanese"], "한국어": ["Korean"], "tieng viet": ["Vietnamese"],
        "hong kong": ["Cantonese"], "cantonese spoken 2000": ["Cantonese"],
        "portugese": ["Portuguese"], "ukranian": ["Ukrainian"], "mandrain": ["Mandarin"],  # typing slips
        "klingon": ["Klingon"], "welsh": [], "danish": [], "zulu deck": [], "kiswahili": ["Swahili"],
    }
    assert dict(zip(cases, search(*cases))) == cases


@pytest.mark.skipif(not NODE, reason="needs Node")
def test_search_shows_everything_when_nothing_is_asked():
    blank, spaces, half, deck = search("", "  ", "lea", "deck")
    assert blank is spaces is half is None and len(deck) == len(DECKS)


@pytest.mark.skipif(not NODE, reason="needs Node")
def test_every_deck_is_found_by_its_language():
    assert all(d.language in found for d, found in zip(DECKS, search(*[d.language for d in DECKS])))


def test_home_page_has_the_search(client):
    c, main = client
    page = c.get("/").text
    assert 'role="search"' in page and '<label for="deck-query">' in page and "/static/deck-search.js" in page
    listed = [p.search_text for p in main.CATALOG.values() if not p.hidden]
    assert [unescape(t) for t in re.findall(r'class="rack" data-search="([^"]*)"', page)] == listed
    assert 'href="/#deck-search"' in c.get("/about").text
