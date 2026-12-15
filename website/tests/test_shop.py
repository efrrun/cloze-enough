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


def test_checkout_enables_managed_payments(client, monkeypatch):
    c, _ = client
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return stripe.checkout.Session.construct_from({"url": "https://checkout.stripe.com/x"}, "k")

    monkeypatch.setattr(stripe.checkout.Session, "create_async", _async(fake_create))
    r = c.post("/checkout", data={"slug": "test-deck"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "https://checkout.stripe.com/x"
    assert captured["managed_payments"] == {"enabled": True}
    assert captured["line_items"][0]["price"] == "price_test"


def test_webhook_rejects_bad_signature(client):
    c, _ = client
    r = c.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "bad"})
    assert r.status_code == 400


def test_webhook_fulfils_once_and_download_limit(client, monkeypatch):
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
    assert c.get(f"/download/{token}").status_code == 200
    assert c.get(f"/download/{token}").status_code == 410  # MAX_DOWNLOADS=2
    assert c.get("/download/not-a-token").status_code == 410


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
    c.post("/checkout", data={"slug": "test-deck"}, follow_redirects=False)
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
    c.get(f"/download/{old}")
    c.get(f"/download/{old}")  # used up (MAX_DOWNLOADS=2)

    sent = []
    monkeypatch.setattr(main.config, "RESEND_API_KEY", "re_test")
    monkeypatch.setattr(main.emailer, "send_relink_email", _async(lambda to, links: sent.append((to, links)) or True))
    r = c.post("/resend", data={"email": "BUYER@example.com "})
    assert r.status_code == 200 and "we've emailed it" in r.text
    assert len(sent) == 1 and sent[0][0] == "buyer@example.com"
    new_url = sent[0][1][0][1]
    new = new_url.rsplit("/", 1)[1]
    assert new != old
    assert c.get(f"/download/{old}").status_code == 410
    assert c.get(f"/download/{new}").status_code == 200  # count was reset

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
    assert "It&#39;s raining." in page and "#900" in page
    assert 'href="https://tatoeba.org/en/sentences/show/12"' in page
    assert "<b>x</b>" not in page  # card text is escaped


def test_policy_pages_render_and_are_linked(client):
    c, _ = client
    home = c.get("/").text
    for path, heading in [("/terms", "Terms of sale"), ("/privacy", "Privacy policy"), ("/refunds", "Refund policy")]:
        r = c.get(path)
        assert r.status_code == 200 and heading in r.text
        assert f'href="{path}"' in home
    assert "30 days" in c.get("/refunds").text
