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
    cards = [{"id": f"c{i}", "word": f"w{i}", "before": "a ", "after": " b", "meaning": "m"}
             for i in range(30)]
    (study_dir / "cards.json").write_text(json.dumps({"cards": cards}))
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
    assert [card["id"] for card in q["cards"]][:3] == ["c0", "c1", "c2"]
    assert q["cards"][0]["kind"] == "new" and q["cards"][0]["word"] == "w0"


def test_review_schedules_with_fsrs_and_logs(study_client):
    c, _ = study_client
    give_order()
    sign_in(c)
    r = c.post("/api/study/test-deck/review", json={"card_id": "c0", "rating": 3, "duration_ms": 4000},
               headers=ORIGIN)
    assert r.status_code == 200, r.text
    due = datetime.fromisoformat(r.json()["due"])
    assert timedelta(minutes=5) < due - datetime.now(timezone.utc) < timedelta(minutes=15)
    q = c.get("/api/study/test-deck/queue").json()
    assert q["counts"]["new"] == 19
    assert "c0" not in [card["id"] for card in q["cards"]]
    csv = c.get("/account/history.csv").text
    assert csv.splitlines()[0].startswith("deck_slug,card_id,rating")
    assert "test-deck,c0,3" in csv


def test_easy_card_moves_out_by_days(study_client):
    c, _ = study_client
    give_order()
    sign_in(c)
    r = c.post("/api/study/test-deck/review", json={"card_id": "c1", "rating": 4}, headers=ORIGIN)
    due = datetime.fromisoformat(r.json()["due"])
    assert due - datetime.now(timezone.utc) > timedelta(days=1)


def test_due_cards_come_back(study_client):
    c, _ = study_client
    from app import accounts, study
    give_order()
    user = run(accounts.sign_in("dev", "u", "buyer@example.com", True, "U"))
    then = datetime.now(timezone.utc) - timedelta(days=30)
    run(study.review(user["id"], "test-deck", "c5", 3, now=then))
    run(study.review(user["id"], "test-deck", "c5", 3, now=then + timedelta(minutes=10)))
    q = run(study.queue(user["id"], "test-deck"))
    assert q["cards"][0]["id"] == "c5" and q["cards"][0]["kind"] == "review"
    assert q["counts"]["review"] == 1


def test_review_rejects_bad_input_and_cross_site(study_client):
    c, _ = study_client
    give_order()
    sign_in(c)
    url = "/api/study/test-deck/review"
    assert c.post(url, json={"card_id": "nope", "rating": 3}, headers=ORIGIN).status_code == 400
    assert c.post(url, json={"card_id": "c0", "rating": 7}, headers=ORIGIN).status_code == 400
    assert c.post(url, json={"card_id": "c0", "rating": 3}).status_code == 403
    assert c.post(url, json={"card_id": "c0", "rating": 3},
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
    run(study.review(user["id"], "test-deck", "c0", 3))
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
