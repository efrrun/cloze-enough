from pathlib import Path
import stripe


def _async(fn):
    """Wrap a plain function as a coroutine function, to fake async Stripe/email calls."""
    async def wrapper(*a, **k):
        return fn(*a, **k)
    return wrapper


def fake_session(paid=True, session_id="cs_test_1"):
    return stripe.checkout.Session.construct_from({
        "id": session_id,
        "payment_status": "paid" if paid else "unpaid",
        "metadata": {"slug": "test-deck"},
        "customer_details": {"email": "buyer@example.com"},
        "amount_total": 1000,
        "currency": "usd",
        "line_items": {"data": [{"price": {"id": "price_test"}}]},
    }, "sk_test_dummy")


def webhook(client, monkeypatch, session_id="cs_test_1"):
    event = {"type": "checkout.session.completed", "data": {"object": {"id": session_id}}}
    monkeypatch.setattr(stripe.Webhook, "construct_event", lambda *a, **k: event)
    return client.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "x"})


def test_pages_render(client):
    c, _ = client
    assert c.get("/").status_code == 200
    assert "Testish" in c.get("/decks/test-deck").text
    assert c.get("/about").status_code == 200
    assert c.get("/decks/nope").status_code == 404


def test_browsers_get_html_error_pages(client):
    c, _ = client
    r = c.get("/decks/nope", headers={"accept": "text/html"})
    assert r.status_code == 404 and "Page not found" in r.text and 'class="felt"' in r.text
    r = c.post("/checkout", data={"slug": "test-deck"}, headers={"accept": "text/html"})
    assert r.status_code == 400 and "tick the box" in r.text
    # Webhooks and API clients keep FastAPI's JSON
    assert c.get("/decks/nope").json() == {"detail": "Not Found"}


def test_checkout_enables_managed_payments(client, monkeypatch):
    c, _ = client
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return stripe.checkout.Session.construct_from({"url": "https://checkout.stripe.com/x"}, "k")

    monkeypatch.setattr(stripe.checkout.Session, "create_async", _async(fake_create))
    r = c.post("/checkout", data={"slug": "test-deck", "consent": "yes"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "https://checkout.stripe.com/x"
    assert captured["managed_payments"] == {"enabled": True}
    assert captured["line_items"][0]["price"] == "price_test"


def test_webhook_rejects_bad_signature(client):
    c, _ = client
    r = c.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "bad"})
    assert r.status_code == 400


def test_webhook_fulfils_once_and_links_never_run_out(client, monkeypatch):
    c, main = client
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", _async(lambda *a, **k: fake_session()))

    # Stripe may deliver the same event twice; we must create only one order.
    assert webhook(c, monkeypatch).status_code == 200
    assert webhook(c, monkeypatch).status_code == 200
    with main.db.connect() as conn:
        rows = conn.execute("SELECT * FROM orders").fetchall()
    assert len(rows) == 1
    token = rows[0]["download_token"]

    r = c.get(f"/download/{token}")
    assert r.status_code == 200 and r.content == b"fake apkg"
    for _ in range(12):  # no download cap
        assert c.get(f"/download/{token}").status_code == 200
    with main.db.connect() as conn:
        row = conn.execute("SELECT download_count FROM orders").fetchone()
    assert row[0] == 13  # still counted, for the owner tools
    assert c.get("/download/not-a-token").status_code == 404


def test_old_expired_links_still_work(client, monkeypatch):
    c, main = client
    _buy(c, monkeypatch)
    with main.db.connect() as conn:
        conn.execute("UPDATE orders SET expires_at = '2020-01-01T00:00:00+00:00', download_count = 99")
        token = conn.execute("SELECT download_token FROM orders").fetchone()[0]
    assert c.get(f"/download/{token}").status_code == 200


def test_unpaid_session_not_fulfilled(client, monkeypatch):
    c, main = client
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", _async(lambda *a, **k: fake_session(paid=False)))
    webhook(c, monkeypatch)
    r = c.get("/success", params={"session_id": "cs_test_1"})
    assert "Payment processing" in r.text
    with main.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0


def test_success_page_fulfils_before_webhook(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", _async(lambda *a, **k: fake_session()))
    r = c.get("/success", params={"session_id": "cs_test_1"})
    assert "Thanks for your purchase" in r.text
    assert "/download/" in r.text


def test_checkout_uses_hosted_page(client, monkeypatch):
    c, _ = client
    captured = {}
    monkeypatch.setattr(stripe.checkout.Session, "create_async", _async(lambda **kw: captured.update(kw) or
                        stripe.checkout.Session.construct_from({"url": "https://checkout.stripe.com/x"}, "k")))
    c.post("/checkout", data={"slug": "test-deck", "consent": "yes"}, follow_redirects=False)
    assert captured["ui_mode"] == "hosted_page"


def test_price_mismatch_not_fulfilled(client, monkeypatch):
    c, main = client
    s = fake_session()
    s.line_items.data[0].price.id = "price_someone_elses"
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", _async(lambda *a, **k: s))
    webhook(c, monkeypatch)
    with main.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0


def test_async_payment_failed_acknowledged(client, monkeypatch):
    c, main = client
    event = {"type": "checkout.session.async_payment_failed", "data": {"object": {"id": "cs_test_1"}}}
    monkeypatch.setattr(stripe.Webhook, "construct_event", lambda *a, **k: event)
    assert c.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "x"}).status_code == 200
    with main.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0


def test_stripe_outage_makes_webhook_retry(client, monkeypatch):
    c, main = client
    def boom(*a, **k):
        raise stripe.APIConnectionError("down")
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", _async(boom))
    from fastapi.testclient import TestClient
    c = TestClient(main.app, raise_server_exceptions=False)
    assert webhook(c, monkeypatch).status_code == 500  # Stripe will redeliver


def test_success_and_download_headers(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", _async(lambda *a, **k: fake_session()))
    r = c.get("/success", params={"session_id": "cs_test_1"})
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "no-store"


def test_coming_soon_deck_cannot_be_bought(client, monkeypatch):
    c, _ = client
    page = c.get("/decks/soon-deck").text
    assert "Coming soon" in page and "/checkout" not in page
    monkeypatch.setattr(stripe.checkout.Session, "create_async", _async(lambda **kw: (_ for _ in ()).throw(AssertionError("must not call Stripe"))))
    assert c.post("/checkout", data={"slug": "soon-deck"}).status_code == 409


def test_real_catalog_loads_and_matches_pipeline_names():
    """catalog.json must parse, and file names must follow brand.file_name()."""
    import json, re
    from pathlib import Path
    data = json.loads((Path(__file__).parent.parent / "catalog.json").read_text(encoding="utf-8"))
    for p in data["products"]:
        assert p["file"] == f"Cloze Enough - {p['language']} - {p['product']}.apkg"
        assert re.fullmatch(r"[a-z0-9-]+", p["slug"])


def _buy(c, monkeypatch, session_id="cs_test_1"):
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", _async(lambda *a, **k: fake_session(session_id=session_id)))
    webhook(c, monkeypatch, session_id)


def test_success_page_only_claims_email_when_sent(client, monkeypatch):
    c, _ = client  # no RESEND_API_KEY, so nothing is emailed
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", _async(lambda *a, **k: fake_session()))
    assert "emailed it" not in c.get("/success", params={"session_id": "cs_test_1"}).text


def test_resend_replaces_link_and_rate_limits(client, monkeypatch):
    c, main = client
    _buy(c, monkeypatch)
    with main.db.connect() as conn:
        old = conn.execute("SELECT download_token FROM orders").fetchone()[0]

    sent = []
    monkeypatch.setattr(main.config, "RESEND_API_KEY", "re_test")
    monkeypatch.setattr(main.emailer, "send_relink_email", _async(lambda to, links: sent.append((to, links)) or True))
    r = c.post("/resend", data={"email": "BUYER@example.com "})
    assert r.status_code == 200 and "we've emailed it" in r.text
    assert len(sent) == 1 and sent[0][0] == "buyer@example.com"
    new_url = sent[0][1][0][1]
    new = new_url.rsplit("/", 1)[1]
    assert new != old
    assert c.get(f"/download/{old}").status_code == 404
    assert c.get(f"/download/{new}").status_code == 200

    # A second request straight away sends nothing.
    c.post("/resend", data={"email": "buyer@example.com"})
    assert len(sent) == 1


def test_resend_unknown_email_looks_the_same(client, monkeypatch):
    c, main = client
    _buy(c, monkeypatch)
    sent = []
    monkeypatch.setattr(main.config, "RESEND_API_KEY", "re_test")
    monkeypatch.setattr(main.emailer, "send_relink_email", _async(lambda to, links: sent.append(to) or True))
    known = c.post("/resend", data={"email": "buyer@example.com"}).text
    unknown = c.post("/resend", data={"email": "nobody@example.com"}).text
    assert known == unknown and sent == ["buyer@example.com"]


def test_resend_keeps_old_link_if_email_fails(client, monkeypatch):
    c, main = client
    _buy(c, monkeypatch)
    with main.db.connect() as conn:
        old = conn.execute("SELECT download_token FROM orders").fetchone()[0]
    monkeypatch.setattr(main.config, "RESEND_API_KEY", "re_test")
    monkeypatch.setattr(main.emailer, "send_relink_email", _async(lambda to, links: False))
    c.post("/resend", data={"email": "buyer@example.com"})
    assert c.get(f"/download/{old}").status_code == 200


def test_resend_without_email_service_points_to_support(client):
    c, _ = client
    page = c.get("/resend").text
    assert "<form" not in page and "mailto:" in page


def test_old_database_gets_new_column(client, tmp_path):
    _, main = client
    import sqlite3
    with sqlite3.connect(main.config.DB_PATH) as conn:
        conn.execute("ALTER TABLE orders DROP COLUMN last_resend_at")
    main.db.init_db()
    with sqlite3.connect(main.config.DB_PATH) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(orders)")]
    assert "last_resend_at" in cols


def test_admin_off_without_password(client):
    c, _ = client
    assert c.get("/admin").status_code == 404


def test_admin_requires_password_and_lists_orders(client, monkeypatch):
    c, main = client
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", _async(lambda *a, **k: fake_session()))
    webhook(c, monkeypatch)
    monkeypatch.setattr(main.config, "ADMIN_PASSWORD", "correct horse battery")
    assert c.get("/admin").status_code == 401
    assert c.get("/admin", auth=("x", "wrong")).status_code == 401
    r = c.get("/admin", auth=("anyone", "correct horse battery"))
    assert r.status_code == 200
    assert "buyer@example.com" in r.text and "10.00 USD" in r.text and "/download/" in r.text
    assert r.headers["cache-control"] == "no-store"


def test_admin_off_with_short_password(client, monkeypatch):
    c, main = client
    monkeypatch.setattr(main.config, "ADMIN_PASSWORD", "short")
    assert c.get("/admin", auth=("x", "short")).status_code == 404
def test_robots_sitemap_and_share_tags(client):
    c, _ = client
    robots = c.get("/robots.txt").text
    assert "Disallow: /download/" in robots and "Sitemap: http://localhost:8000/sitemap.xml" in robots
    sitemap = c.get("/sitemap.xml")
    assert sitemap.headers["content-type"].startswith("application/xml")
    assert "<loc>http://localhost:8000/decks/test-deck</loc>" in sitemap.text
    assert "/success" not in sitemap.text
    page = c.get("/decks/test-deck").text
    assert '<meta property="og:title" content="Cloze Enough: Testish - Core 2000">' in page
    assert '<link rel="canonical" href="http://localhost:8000/decks/test-deck">' in page
    assert 'name="robots"' not in page
    assert 'content="noindex"' in c.get("/cancel").text
def test_real_previews_match_catalog():
    """Every previews/<slug>.json belongs to a catalog deck and has well-formed cards."""
    import json
    from pathlib import Path
    root = Path(__file__).parent.parent
    slugs = {p["slug"] for p in json.loads((root / "catalog.json").read_text(encoding="utf-8"))["products"]}
    for f in (root / "previews").glob("*.json"):
        if f.stem == "daily":
            continue
        assert f.stem in slugs
        cards = json.loads(f.read_text(encoding="utf-8"))["cards"]
        assert cards
        for c in cards:
            assert c["blank"] and c["translation"] and c["credit"].startswith("Tatoeba #")


def test_preview_cards_shown_with_credits(client, tmp_path, monkeypatch):
    import json, sys
    previews = tmp_path / "previews"
    previews.mkdir()
    (previews / "test-deck.json").write_text(json.dumps({"cards": [
        {"rank": 5, "word": "ulan", "reading": "", "meaning": "rain", "before": "May ", "blank": "ulan",
         "after": " ngayon.", "translation": "It's raining.", "credit": "Tatoeba #12 (a) / #34 (b)", "lang": "tl"},
        {"rank": 900, "word": "<b>x</b>", "reading": "", "meaning": "m", "before": "", "blank": "x",
         "after": "", "translation": "t", "credit": "Tatoeba #56 (c)", "lang": "tl"},
    ]}))
    monkeypatch.setenv("PREVIEWS_DIR", str(previews))
    for mod in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    from fastapi.testclient import TestClient
    import app.main as main
    page = TestClient(main.app).get("/decks/test-deck").text
    assert "It&#39;s raining." in page and "word 900" in page  # both cards sit on the felt
    assert 'href="https://tatoeba.org/en/sentences/show/12"' in page
    assert "<b>x</b>" not in page  # card text is escaped


def test_policy_pages_render_and_are_linked(client):
    c, _ = client
    home = c.get("/").text
    for path, heading in [("/terms", "Terms of sale"), ("/privacy", "Privacy policy"), ("/refunds", "Refund policy")]:
        r = c.get(path)
        assert r.status_code == 200 and heading in r.text
        assert f'href="{path}"' in home
    assert "All sales are final" in c.get("/refunds").text


def _reload_with(monkeypatch, **env):
    import sys
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    for mod in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    from fastapi.testclient import TestClient
    import app.main as main
    return TestClient(main.app), main


def test_hidden_test_product_only_in_test_mode(client, monkeypatch, tmp_path):
    c, main = _reload_with(monkeypatch, TEST_PRICE_ID="price_tp")
    page = c.get("/decks/test-purchase")
    assert page.status_code == 200
    assert page.headers["X-Robots-Tag"] == "noindex" and 'content="noindex"' in page.text
    assert "test-purchase" not in c.get("/").text
    assert "test-purchase" not in c.get("/sitemap.xml").text
    assert main.by_price_id("price_tp").slug == "test-purchase"

    # With a live key the test product disappears.
    c, main = _reload_with(monkeypatch, TEST_PRICE_ID="price_tp", STRIPE_SECRET_KEY="sk_live_x")
    assert c.get("/decks/test-purchase").status_code == 404
    assert main.by_price_id("price_tp") is None


def test_catalog_refresh_keeps_imported_reference(client, monkeypatch):
    c, main = client
    from app import catalog, config
    before = main.CATALOG
    config.load({**__import__("os").environ, "TEST_PRICE_ID": "price_tp"})
    main.configure()
    assert main.CATALOG is before and "test-purchase" in main.CATALOG
    assert c.get("/decks/test-purchase").status_code == 200
    config.load({**__import__("os").environ, "TEST_PRICE_ID": ""})
    main.configure()
    assert "test-purchase" not in catalog.CATALOG


def test_stripe_webhook_script(monkeypatch, tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "stripe_webhook", Path(__file__).resolve().parent.parent / "scripts" / "stripe_webhook.py")
    sw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sw)
    url = "https://x.example/webhooks/stripe"
    state = {"endpoints": []}
    calls = []

    def fake_call(method, path, data=None):
        calls.append((method, path))
        if method == "GET":
            return {"data": list(state["endpoints"]), "has_more": False}
        if method == "DELETE":
            state["endpoints"] = [e for e in state["endpoints"] if not path.endswith(e["id"])]
            return {}
        if path == "/webhook_endpoints":
            assert ("url", url) in data
            e = {"id": f"we_{len(calls)}", "url": url, "status": "enabled",
                 "enabled_events": [v for k, v in data if k == "enabled_events[]"],
                 "metadata": {k[9:-1]: v for k, v in data if k.startswith("metadata[")}}
            state["endpoints"].append(e)
            return {**e, "secret": "whsec_new"}
        return {}

    monkeypatch.setattr(sw, "call", fake_call)
    secret = tmp_path / "s"
    sw.ensure("https://x.example/", str(secret), recreate=False)
    assert secret.read_text() == "whsec_new" and len(state["endpoints"]) == 1
    assert oct(secret.stat().st_mode & 0o777) == "0o600"

    secret.unlink()
    sw.ensure("https://x.example", str(secret), recreate=False)  # already there: nothing new
    assert not secret.exists() and len(state["endpoints"]) == 1

    sw.ensure("https://x.example", str(secret), recreate=True)  # Worker lost the secret
    assert secret.exists() and len(state["endpoints"]) == 1
    sw.delete("https://x.example")
    assert state["endpoints"] == []

    # An endpoint made by hand, or in the other Stripe mode before switching from a test key to a
    # live key: the Worker can't verify its events, so it is replaced and the new secret stored.
    state["endpoints"] = [{"id": "we_hand", "url": url, "status": "enabled", "metadata": {},
                           "enabled_events": list(sw.EVENTS)}]
    secret.unlink()
    sw.ensure("https://x.example", str(secret), recreate=False)
    assert secret.exists() and [e["id"] for e in state["endpoints"]] != ["we_hand"]
    assert len(state["endpoints"]) == 1


def test_stripe_client_goes_through_net_request(client, monkeypatch):
    import asyncio
    from app import net
    seen = {}

    async def fake_request(method, url, headers, body=None, timeout=30):
        seen.update(method=method, url=url, body=body)
        return b'{"ok": true}', 200, {"request-id": "req_1"}

    monkeypatch.setattr(net, "request", fake_request)
    out = asyncio.run(net.StripeFetchClient().request_async(
        "post", "https://api.stripe.com/v1/x", {"A": "b"}, "a=1"))
    assert out == (b'{"ok": true}', 200, {"request-id": "req_1"})
    assert seen == {"method": "POST", "url": "https://api.stripe.com/v1/x", "body": "a=1"}

    async def broken(*a, **k):
        raise NotImplementedError

    monkeypatch.setattr(net, "request", broken)
    import pytest
    with pytest.raises(stripe.APIConnectionError):
        asyncio.run(net.StripeFetchClient().request_async("get", "https://x", {}))
    assert isinstance(stripe.default_http_client, net.StripeFetchClient)


def test_email_sent_through_net_request(client, monkeypatch):
    import asyncio, json
    from app import config, emailer, net
    sent = {}

    async def fake_request(method, url, headers, body=None, timeout=30):
        sent.update(url=url, body=json.loads(body), auth=headers["Authorization"])
        return b"{}", 200, {}

    monkeypatch.setattr(net, "request", fake_request)
    monkeypatch.setattr(config, "RESEND_API_KEY", "re_test")
    assert asyncio.run(emailer._send("a@example.com", "Hi", "Body"))
    assert sent["url"] == "https://api.resend.com/emails" and sent["body"]["to"] == ["a@example.com"]

    async def refused(*a, **k):
        return b"bad", 422, {}

    monkeypatch.setattr(net, "request", refused)
    assert not asyncio.run(emailer._send("a@example.com", "Hi", "Body"))
def test_checkout_requires_delivery_consent(client, monkeypatch):
    c, main = client
    called = []
    monkeypatch.setattr(stripe.checkout.Session, "create_async", _async(lambda **k: called.append(k)))
    assert c.post("/checkout", data={"slug": "test-deck"}).status_code == 400
    assert not called
    main.config.DEV_LOGIN = True
    c.get("/auth/dev", params={"email": "buyer@example.com"})
    page = c.get("/decks/test-deck").text
    assert 'name="consent"' in page and "required" in page


def test_daily_sentences_fill_one_tray():
    """previews/daily.json: every day's sentence has the same number of tiles, with a credit."""
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).parent.parent / "previews" / "daily.json").read_text(encoding="utf-8"))
    punct = set("，。？！、；：「」『』（）…—,.?!～~ ")
    assert len(data["days"]) >= 7
    for c in data["days"]:
        assert sum(ch not in punct for ch in c["before"] + c["blank"] + c["after"]) == data["tiles"]
        assert c["lang"][:2] in ("zh", "ja", "ko") and c["credit"].startswith("Tatoeba #")


def test_home_page_shows_a_different_sentence_each_day(client):
    from datetime import date
    client, main = client
    catalog = main.catalog
    days = [catalog.daily_card(date(2027, 1, d)) for d in range(1, 4)]
    assert len({(c["lang"], c["rank"]) for c in days}) == 3
    html = client.get("/").text
    today = catalog.daily_card()
    assert "Today's puzzle" in html and f'class="face front">{today["blank"][0]}<' in html


def test_tile_flip_is_the_same_for_every_language(client):
    """The daily card is always tiles; the 碰 is only seen (no speech), and a word's tiles turn together."""
    from pathlib import Path
    client, main = client
    html = client.get("/").text
    assert "has-tiles" in html and "speechSynthesis" not in html and "pong(card, 0.33)" in html
    css = (Path(__file__).parent.parent / "static" / "style.css").read_text(encoding="utf-8")
    assert "--stagger" not in css and ".col + .col" not in css


def test_every_card_flips_the_same_way(client):
    """Every deck page card, in every script, hides its word on a tile that turns over (no fading blank),
    with a 碰 stamp; Japanese and Korean sentences are tiles like Chinese."""
    client, main = client
    for p in main.CATALOG.values():
        if p.hidden or not p.hero_card:
            continue
        html = client.get(f"/decks/{p.slug}").text
        assert 'class="blank"' not in html and 'class="tile turn"' in html and 'class="call"' in html, p.slug
        if p.language in ("Japanese", "Korean"):
            assert 'class="tiles"' in html, p.slug


def test_deck_rows_share_the_same_meanings(client):
    """Every listed deck has its own word for each meaning in every set, and the home page reel shows them."""
    import json
    from pathlib import Path
    from app.catalog import SAMPLE_MEANINGS
    data = json.loads((Path(__file__).parent.parent / "catalog.json").read_text(encoding="utf-8"))
    for p in data["products"]:
        if not p.get("hidden"):
            words = p.get("sample_words", [])
            assert [len(w) for w in words] == [len(m) for m in SAMPLE_MEANINGS], p["slug"]
            assert all(w.strip() for s in words for w in s), p["slug"]
    c, _ = client
    page = c.get("/").text
    assert "data-reel" in page and "reel-toggle" in page
    assert all(f'">{m}</span>' in page for s in SAMPLE_MEANINGS for m in s)


def test_deck_page_felt_shows_three_sample_cards(client, tmp_path, monkeypatch):
    import json, sys
    previews = tmp_path / "previews"
    previews.mkdir()
    cards = [{"rank": i, "word": f"w{i}", "reading": "", "meaning": "m", "before": "", "blank": f"w{i}", "after": "",
              "translation": f"Sentence {i}.", "credit": f"Tatoeba #{i}", "lang": "tl"} for i in range(1, 9)]
    (previews / "test-deck.json").write_text(json.dumps({"cards": cards}))
    monkeypatch.setenv("PREVIEWS_DIR", str(previews))
    for mod in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    from fastapi.testclient import TestClient
    import app.main as main
    page = TestClient(main.app).get("/decks/test-deck").text
    felt, more = page.split('id="preview-heading"')
    assert felt.count('class="slide') == 3 and "Card <span class=\"num\" data-deck-at>1</span> of 3" in felt
    assert 'aria-label="Previous sample card"' in felt and 'aria-label="Next sample card"' in felt
    assert all(f"Sentence {i}." in felt for i in (1, 2, 3))
    assert all(f"#{i}" in more for i in range(4, 9)) and "Sentence 3." not in more


def test_home_reel_has_tug_arrows(client):
    c, _ = client
    page = c.get("/").text
    assert 'data-tug="-1"' in page and 'data-tug="1"' in page
    assert 'data-tug="1" aria-label="Next deck"' in page and 'data-tug="-1" aria-label="Previous deck"' in page


def test_catalog_holds_no_price_ids():
    """Price IDs differ between Stripe test and live mode, so the deploy fills them in
    (scripts/stripe_prices.py). catalog.json marks ready decks and their price instead."""
    import json
    data = json.loads((Path(__file__).parent.parent / "catalog.json").read_text(encoding="utf-8"))
    for p in data["products"]:
        assert not p.get("stripe_price_id") and not p.get("price_display"), p["slug"]
        if p.get("ready"):
            assert int(p.get("price_cents", 0)) >= 100, f"{p['slug']} is ready but has no price"


def test_stripe_prices_only_sell_ready_decks_with_a_live_key(tmp_path, monkeypatch):
    import importlib.util, json
    spec = importlib.util.spec_from_file_location(
        "stripe_prices", Path(__file__).parent.parent / "scripts" / "stripe_prices.py")
    sp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sp)
    catalog = {"products": [
        {"slug": "a-core-2000", "language": "A", "product": "Core 2000", "ready": True, "price_cents": 1500},
        {"slug": "b-core-2000", "language": "B", "product": "Core 2000", "ready": False, "price_cents": 1500},
        {"slug": "c-core-2000", "language": "C", "product": "Core 2000", "ready": True},
    ]}
    asked = []
    out = sp.fill(catalog, lambda item: asked.append(item["slug"]) or "price_x")
    assert asked == ["a-core-2000"]
    a, b, c = out["products"]
    assert (a["stripe_price_id"], a["price_display"]) == ("price_x", "CA$15")
    assert "stripe_price_id" not in b and "stripe_price_id" not in c
    assert sp.price_display(1499) == "CA$14.99"
    assert sp.lookup_key("a-core-2000", 1500) == "cloze-enough:a-core-2000:1500:cad"

    # A test key leaves everything Coming soon, so the public site never sells through a sandbox.
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_dummy")
    monkeypatch.setattr(sp, "ensure_price", lambda item: (_ for _ in ()).throw(AssertionError("called Stripe")))
    monkeypatch.setattr(sp.sys, "argv", ["stripe_prices.py", str(tmp_path / "out.json")])
    sp.main()
    written = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert not any(p.get("stripe_price_id") for p in written["products"])


def test_anki_screenshots_exist():
    """A deck has either no Anki pictures yet or all three (scripts/anki_shots.py), in the page's order."""
    import json
    root = Path(__file__).parent.parent
    for p in json.loads((root / "catalog.json").read_text(encoding="utf-8"))["products"]:
        if p["screenshots"]:
            assert p["screenshots"] == [f"shots/{p['slug']}-{name}.webp" for name in ("question", "answer", "decks")]
            assert all((root / "static" / s).is_file() for s in p["screenshots"])
