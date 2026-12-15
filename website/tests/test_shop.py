import stripe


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

    monkeypatch.setattr(stripe.checkout.Session, "create", fake_create)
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
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lambda *a, **k: fake_session())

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
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lambda *a, **k: fake_session(paid=False))
    webhook(c, monkeypatch)
    r = c.get("/success", params={"session_id": "cs_test_1"})
    assert "Payment processing" in r.text
    with main.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0


def test_success_page_fulfils_before_webhook(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lambda *a, **k: fake_session())
    r = c.get("/success", params={"session_id": "cs_test_1"})
    assert "Thanks for your purchase" in r.text
    assert "/download/" in r.text


def test_checkout_uses_hosted_page(client, monkeypatch):
    c, _ = client
    captured = {}
    monkeypatch.setattr(stripe.checkout.Session, "create", lambda **kw: captured.update(kw) or
                        stripe.checkout.Session.construct_from({"url": "https://checkout.stripe.com/x"}, "k"))
    c.post("/checkout", data={"slug": "test-deck"}, follow_redirects=False)
    assert captured["ui_mode"] == "hosted_page"


def test_price_mismatch_not_fulfilled(client, monkeypatch):
    c, main = client
    s = fake_session()
    s.line_items.data[0].price.id = "price_someone_elses"
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lambda *a, **k: s)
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
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", boom)
    from fastapi.testclient import TestClient
    c = TestClient(main.app, raise_server_exceptions=False)
    assert webhook(c, monkeypatch).status_code == 500  # Stripe will redeliver


def test_success_and_download_headers(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lambda *a, **k: fake_session())
    r = c.get("/success", params={"session_id": "cs_test_1"})
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "no-store"


def test_coming_soon_deck_cannot_be_bought(client, monkeypatch):
    c, _ = client
    page = c.get("/decks/soon-deck").text
    assert "Coming soon" in page and "/checkout" not in page
    monkeypatch.setattr(stripe.checkout.Session, "create",
                        lambda **kw: (_ for _ in ()).throw(AssertionError("must not call Stripe")))
    assert c.post("/checkout", data={"slug": "soon-deck"}).status_code == 409


def test_real_catalog_loads_and_matches_pipeline_names():
    """catalog.json must parse, and file names must follow brand.file_name()."""
    import json, re
    from pathlib import Path
    data = json.loads((Path(__file__).parent.parent / "catalog.json").read_text(encoding="utf-8"))
    for p in data["products"]:
        assert p["file"] == f"Cloze Enough - {p['language']} - {p['product']}.apkg"
        assert re.fullmatch(r"[a-z0-9-]+", p["slug"])
