"""Accounts, sessions and FSRS study."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

ORIGIN = {"origin": "http://testserver"}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def study_client(client, tmp_path, monkeypatch):
    c, main = client
    from app import config, study

    monkeypatch.setattr(config, "DEV_LOGIN", True)
    study_dir = tmp_path / "files" / "study" / "test-deck"
    study_dir.mkdir(parents=True)
    ids = [f"c{i}/0" for i in range(30)] + ["c0/1", "c1/1"]
    (study_dir / "ids.json").write_text(json.dumps({"ids": ids, "version": "abc123", "bytes": 9}))
    study.clear_cache()
    return c, main


def sign_in(c, email="buyer@example.com"):
    r = c.get("/auth/dev", params={"email": email}, follow_redirects=False)
    assert r.status_code == 303
    return r


def give_order(email="buyer@example.com", slug="test-deck", session_id="cs_1"):
    from app import db
    run(db.create_order_if_new(session_id, slug, email, 1000, "usd"))


def test_study_needs_sign_in_and_ownership(study_client):
    c, _ = study_client
    assert c.get("/api/study/test-deck/queue").status_code == 401
    sign_in(c)
    assert c.get("/api/me").json()["decks"] == []
    assert c.get("/api/study/test-deck/queue").status_code == 404  # not bought


def test_signing_in_claims_guest_orders_by_verified_email(study_client):
    c, _ = study_client
    give_order(email="Buyer@Example.com")
    sign_in(c, "buyer@example.com")
    assert c.get("/api/me").json()["decks"] == ["test-deck"]


def test_unverified_email_does_not_claim_orders(study_client):
    c, _ = study_client
    from app import accounts
    give_order()
    user = run(accounts.sign_in("google", "sub1", "buyer@example.com", False, "X"))
    assert run(accounts.owned_slugs(user)) == set()


def test_queue_gives_new_cards_up_to_daily_limit(study_client):
    c, _ = study_client
    give_order()
    sign_in(c)
    q = c.get("/api/study/test-deck/queue").json()
    assert q["counts"]["new"] == 20
    assert [card["id"] for card in q["cards"]][:3] == ["c0/0", "c1/0", "c2/0"]
    assert q["cards"][0]["id"] == "c0/0" and q["cards"][0]["kind"] == "new"
    assert q["cards"][0]["intervals"] == ["1m", "6m", "10m", "8d"]


def test_review_schedules_with_fsrs_and_logs(study_client):
    c, _ = study_client
    give_order()
    sign_in(c)
    r = c.post("/api/study/test-deck/review", json={"card_id": "c0/0", "rating": 3, "duration_ms": 4000},
               headers=ORIGIN)
    assert r.status_code == 200, r.text
    due = datetime.fromisoformat(r.json()["due"])
    assert timedelta(minutes=5) < due - datetime.now(timezone.utc) < timedelta(minutes=15)
    q = c.get("/api/study/test-deck/queue").json()
    assert q["counts"]["new"] == 19
    assert "c0/0" not in [card["id"] for card in q["cards"]]
    csv = c.get("/account/history.csv").text
    assert csv.splitlines()[0].startswith("deck_slug,card_id,rating")
    assert "test-deck,c0/0,3" in csv


def test_easy_card_moves_out_by_days(study_client):
    c, _ = study_client
    give_order()
    sign_in(c)
    r = c.post("/api/study/test-deck/review", json={"card_id": "c1/0", "rating": 4}, headers=ORIGIN)
    due = datetime.fromisoformat(r.json()["due"])
    assert due - datetime.now(timezone.utc) > timedelta(days=1)


def test_due_cards_come_back(study_client):
    c, _ = study_client
    from app import accounts, study
    give_order()
    user = run(accounts.sign_in("dev", "u", "buyer@example.com", True, "U"))
    then = datetime.now(timezone.utc) - timedelta(days=30)
    run(study.review(user["id"], "test-deck", "c5/0", 3, now=then))
    run(study.review(user["id"], "test-deck", "c5/0", 3, now=then + timedelta(minutes=10)))
    q = run(study.queue(user["id"], "test-deck"))
    assert q["cards"][0]["id"] == "c5/0" and q["cards"][0]["kind"] == "review"
    assert q["counts"]["review"] == 1


def test_review_rejects_bad_input_and_cross_site(study_client):
    c, _ = study_client
    give_order()
    sign_in(c)
    url = "/api/study/test-deck/review"
    assert c.post(url, json={"card_id": "nope", "rating": 3}, headers=ORIGIN).status_code == 400
    assert c.post(url, json={"card_id": "c0/0", "rating": 7}, headers=ORIGIN).status_code == 400
    assert c.post(url, json={"card_id": "c0/0", "rating": 3}).status_code == 403
    assert c.post(url, json={"card_id": "c0/0", "rating": 3},
                  headers={"origin": "https://evil.example"}).status_code == 403


def test_settings_are_clamped(study_client):
    c, _ = study_client
    give_order()
    sign_in(c)
    r = c.post("/api/study/test-deck/settings", json={"new_per_day": 999, "desired_retention": 0.5},
               headers=ORIGIN)
    assert r.json() == {"new_per_day": 200, "desired_retention": 0.7}


def test_owner_emails_see_every_deck(study_client, monkeypatch):
    c, _ = study_client
    from app import config
    monkeypatch.setattr(config, "OWNER_EMAILS", {"ethan@example.com"})
    sign_in(c, "ethan@example.com")
    assert set(c.get("/api/me").json()["decks"]) >= {"test-deck", "soon-deck"}


def test_logout_and_session_cookie(study_client):
    c, _ = study_client
    r = sign_in(c)
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert c.get("/api/me").json()["signed_in"]
    assert c.post("/auth/logout", headers=ORIGIN, follow_redirects=False).status_code == 303
    assert not c.get("/api/me").json()["signed_in"]


def test_session_tokens_are_stored_hashed(study_client):
    c, _ = study_client
    from app import db
    r = sign_in(c)
    token = r.cookies.get("ce_session") or c.cookies.get("ce_session")
    with db.connect() as conn:
        stored = [row[0] for row in conn.execute("SELECT token_hash FROM sessions")]
    assert token and token not in stored and len(stored[0]) == 64


def test_dev_login_is_off_by_default(client):
    c, _ = client
    assert c.get("/auth/dev", params={"email": "a@b.c"}).status_code == 404


def test_delete_user_removes_study_data_keeps_orders(study_client):
    c, _ = study_client
    from app import accounts, db, study
    give_order()
    user = run(accounts.sign_in("dev", "u", "buyer@example.com", True, "U"))
    run(study.review(user["id"], "test-deck", "c0/0", 3))
    run(accounts.delete_user(user["id"]))
    with db.connect() as conn:
        assert conn.execute("SELECT count(*) FROM review_log").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM card_state").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM users").fetchone()[0] == 0
        assert conn.execute("SELECT user_id FROM orders").fetchone()[0] is None


def test_day_start_rolls_over_at_4am_local():
    from app.study import day_start
    # 10:00 UTC is 02:00 Pacific (UTC-8): still the previous study day, which began 04:00 Pacific = 12:00 UTC.
    now = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
    assert day_start(now, 480) == datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    now = datetime(2026, 12, 16, 13, 0, tzinfo=timezone.utc)
    assert day_start(now, 480) == datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def test_one_new_card_per_word_a_day(study_client):
    c, _ = study_client
    from app import accounts, study
    give_order()
    user = run(accounts.sign_in("dev", "u", "buyer@example.com", True, "U"))
    for i in range(29):
        run(study.review(user["id"], "test-deck", f"c{i}/0", 4))
    run(study.save_settings(user["id"], "test-deck", 50, 0.9))
    q = run(study.queue(user["id"], "test-deck"))
    # c0/1 and c1/1 are siblings of cards introduced today, so only c29/0 is new.
    assert [card["id"] for card in q["cards"]] == ["c29/0"]


def test_deck_file_only_for_owners_and_cached_by_version(study_client):
    c, _ = study_client
    url = "/api/study/test-deck/deck.apkg?v=abc123"
    assert c.get(url).status_code == 401
    sign_in(c, "other@example.com")
    assert c.get(url).status_code == 404
    c.post("/auth/logout", headers=ORIGIN)
    give_order()
    sign_in(c)
    r = c.get(url)
    assert r.status_code == 200 and r.content == b"fake apkg"
    assert r.headers["cache-control"].startswith("private") and r.headers["etag"] == '"abc123"'
    r = c.get(url, headers={"if-none-match": '"abc123"'})
    assert r.status_code == 304 and r.content == b""
    # The old per-deck card text and audio packs are gone: the page reads the .apkg.
    assert c.get("/api/study/test-deck/cards").status_code == 404


def test_deck_list_counts_and_settings(study_client):
    c, _ = study_client
    assert c.get("/api/study/decks").status_code == 401
    give_order()
    sign_in(c)
    decks = c.get("/api/study/decks").json()["decks"]
    assert [d["slug"] for d in decks] == ["test-deck"]
    d = decks[0]
    assert d["ready"] and d["version"] == "abc123" and d["bytes"] == 9
    assert d["counts"] == {"new": 20, "learning": 0, "review": 0}
    c.post("/api/study/test-deck/review", json={"card_id": "c0/0", "rating": 1}, headers=ORIGIN)
    c.post("/api/study/test-deck/settings", json={"new_per_day": 5, "desired_retention": 0.85}, headers=ORIGIN)
    d = c.get("/api/study/decks").json()["decks"][0]
    # c0/0 is learning (due in a minute, so not yet due); 1 of 5 new cards used today.
    assert d["counts"] == {"new": 4, "learning": 0, "review": 0}
    assert d["settings"] == {"new_per_day": 5, "desired_retention": 0.85}


def test_study_page_open_to_everyone_with_locked_decks(study_client):
    c, _ = study_client
    # Signed out: the page opens, every deck locked, with a sample button.
    page = c.get("/study").text
    assert 'data-study="test-deck"' in page and "is-locked" in page
    assert "data-sample" in page and "Sample 1 cards" in page and "/static/study.js" in page
    assert "Sign in if you bought it" in page and "data-settings" not in page
    assert c.get("/study/soon-deck").status_code == 404  # no sample cards to show
    # Signed in without the deck: the same page, still locked.
    sign_in(c, "other@example.com")
    page = c.get("/study/test-deck").text
    assert "is-locked" in page and "Sign in if you bought it" not in page
    c.post("/auth/logout", headers=ORIGIN)
    # Signed in with the deck: it opens unlocked, owned decks first, the rest locked below.
    give_order()
    sign_in(c)
    page = c.get("/study").text
    assert 'data-study="test-deck"' in page and "is-locked" not in page.split('data-study')[0][-200:]
    assert "/static/apkg.js" in page and "data-settings" in page
    decks = json.loads(page.split('id="study-decks">')[1].split("</script>")[0])
    assert [(d["slug"], d["owned"]) for d in decks] == [("test-deck", True)]
    assert c.get("/study/nope").status_code == 404


def test_sample_cards_for_anyone(study_client):
    c, _ = study_client
    cards = c.get("/api/study/test-deck/sample").json()["cards"]
    assert len(cards) == 1 and cards[0]["blank"] == "word" and cards[0]["translation"] == "x"
    assert c.get("/api/study/nope/sample").status_code == 404


def test_real_decks_have_sample_cards():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for item in json.loads((root / "catalog.json").read_text())["products"]:
        if item.get("hidden"):
            continue
        preview = json.loads((root / "previews" / f"{item['slug']}.json").read_text())
        cards = preview.get("sample") or preview["cards"]
        assert 1 <= len(cards[:10]) and all(c["blank"] and c["translation"] for c in cards), item["slug"]


def test_short_interval_labels():
    from app.study import short_interval
    assert [short_interval(timedelta(seconds=s)) for s in (20, 600, 7200, 86400 * 3, 86400 * 75, 86400 * 400)] == \
        ["1m", "10m", "2h", "3d", "2mo", "1.1y"]


def test_pages_need_sign_in_and_ownership(study_client):
    c, _ = study_client
    assert c.get("/study/test-deck", follow_redirects=False).status_code == 200  # open to everyone, locked
    assert c.get("/account", follow_redirects=False).headers["location"] == "/signin?next=/account"
    assert "Sign in" in c.get("/signin").text
    sign_in(c, "other@example.com")
    assert "No decks on this account yet" in c.get("/account").text
    assert c.get("/account/download/test-deck").status_code == 404


def test_owner_pages_and_permanent_downloads(study_client):
    c, _ = study_client
    give_order()
    sign_in(c)
    page = c.get("/account").text
    assert "Study online" in page and "/account/download/test-deck" in page and "Your decks" in page
    assert 'data-study="test-deck"' in c.get("/study/test-deck").text
    for _ in range(5):  # no download cap for account holders
        r = c.get("/account/download/test-deck")
        assert r.status_code == 200 and r.content == b"fake apkg"


def test_signin_next_only_allows_same_site_paths(study_client):
    from app.account_routes import safe_next
    assert safe_next("/study/x") == "/study/x"
    for bad in ("https://evil.example", "//evil.example", "/\\evil.example", None, ""):
        assert safe_next(bad) == "/account"


def test_delete_account_needs_confirmation(study_client):
    c, _ = study_client
    sign_in(c)
    assert c.post("/account/delete", data={"confirm": "nope"}, headers=ORIGIN).status_code == 400
    r = c.post("/account/delete", data={"confirm": "Delete"}, headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303
    assert not c.get("/api/me").json()["signed_in"]


def test_owner_emails_split_on_commas_spaces_and_line_breaks():
    from app import config
    config.load({"OWNER_EMAILS": "A@x.com\nb@y.com, c@z.com\r\n\n"})
    assert config.OWNER_EMAILS == {"a@x.com", "b@y.com", "c@z.com"}
    config.load({})
    assert config.OWNER_EMAILS == set()


def test_owner_public_view(study_client, monkeypatch):
    c, _ = study_client
    from app import config
    monkeypatch.setattr(config, "OWNER_EMAILS", {"ethan@example.com"})
    sign_in(c, "ethan@example.com")
    assert "Public view" in c.get("/account").text
    # As a visitor who isn't signed in
    r = c.post("/owner/view", data={"view": "guest", "next": "/"}, headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303
    assert not c.get("/api/me").json()["signed_in"]
    page = c.get("/").text
    assert 'class="view-bar"' in page and "isn't signed in" in page and 'href="/signin"' in page
    assert c.get("/account", follow_redirects=False).status_code == 303
    # As a buyer who owns every listed deck, with no owner extras
    c.post("/owner/view", data={"view": "buyer"}, headers=ORIGIN)
    me = c.get("/api/me").json()
    assert me["signed_in"] and "test-deck" in me["decks"] and "test-purchase" not in me["decks"]
    account = c.get("/account").text
    assert "owns every deck" in account and "See the site as your customers do" not in account
    # Leaving
    c.post("/owner/view", data={"view": "off"}, headers=ORIGIN)
    assert 'class="view-bar"' not in c.get("/").text
    assert "See the site as your customers do" in c.get("/account").text


def test_public_view_is_owner_only(study_client):
    c, _ = study_client
    sign_in(c, "buyer@example.com")
    assert c.post("/owner/view", data={"view": "guest"}, headers=ORIGIN).status_code == 404
    c.cookies.set("ce_view", "guest")
    assert c.get("/api/me").json()["signed_in"]  # a forged view cookie does nothing
    assert 'class="view-bar"' not in c.get("/").text


def test_form_posts_from_this_site_pass_with_null_origin(study_client):
    """With Referrer-Policy: no-referrer, browsers send Origin: null on form posts."""
    c, _ = study_client
    sign_in(c)
    same = {"origin": "null", "sec-fetch-site": "same-origin"}
    assert c.post("/auth/logout", headers=same, follow_redirects=False).status_code == 303
    sign_in(c)
    cross = {"origin": "null", "sec-fetch-site": "cross-site"}
    assert c.post("/auth/logout", headers=cross).status_code == 403
    assert c.post("/auth/logout", headers={"origin": "null"}).status_code == 403


def test_deck_switch_shuffle_has_words_in_every_language(study_client):
    """The tiles shuffled when switching decks: each listed deck's language, its tag and its sample words."""
    import re
    from app.catalog import CATALOG, LANG_TAGS, pile_words
    pile = pile_words()
    listed = [p for p in CATALOG.values() if not p.hidden and p.sample_words]
    assert [p["slug"] for p in pile] == [p.slug for p in listed]
    for p in pile:
        assert p["lang"] == LANG_TAGS[p["language"]] and p["words"] and all(p["words"])
    c, _ = study_client
    give_order()
    sign_in(c)
    page = c.get("/study").text
    m = re.search(r'<script type="application/json" id="study-pile">(.*?)</script>', page, re.S)
    assert m and len(json.loads(m.group(1))) == len(pile)
    from app import config
    js = (config.BASE_DIR / "static" / "study.js").read_text(encoding="utf-8")
    assert "function shuffle(" in js and "if (reduce.matches" in js  # reduced motion: no shuffle
    assert ".pile { display: none; }" in (config.BASE_DIR / "static" / "style.css").read_text(encoding="utf-8")


def test_nav_shows_who_is_signed_in_and_no_lost_link_tab(study_client):
    c, _ = study_client
    home = c.get("/").text
    assert 'href="/signin">Sign in</a>' in home and "Lost your link" not in home and "Signed in as" not in home
    sign_in(c, "buyer@example.com")
    home = c.get("/").text
    assert "Signed in as" in home and "buyer@example.com" in home
    assert 'href="/signin">Sign in</a>' not in home and "Lost your link" not in home
