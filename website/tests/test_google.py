"""Sign in with Google, and orders landing in accounts."""
import base64
import json
import time
from urllib.parse import parse_qs, urlsplit

import pytest
import stripe


def _token(claims):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{enc({'alg': 'RS256'})}.{enc(claims)}.sig"


@pytest.fixture()
def google(client, monkeypatch):
    c, main = client
    from app import config, net
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", "secret")
    sent = {}
    claims = {"iss": "https://accounts.google.com", "aud": "cid.apps.googleusercontent.com",
              "exp": time.time() + 600, "sub": "1234567890", "email": "buyer@example.com",
              "email_verified": True, "name": "Buyer"}

    async def fake_request(method, url, headers, body=None, timeout=30):
        sent["url"], sent["body"] = url, parse_qs(body.decode())
        return json.dumps({"id_token": _token(claims)}).encode(), 200, {}
    monkeypatch.setattr(net, "request", fake_request)
    return c, sent, claims


def start(c, next_path="/account"):
    r = c.get("/auth/google", params={"next": next_path}, follow_redirects=False)
    assert r.status_code == 303
    q = parse_qs(urlsplit(r.headers["location"]).query)
    return q


def test_google_sign_in_round_trip(google):
    c, sent, _ = google
    q = start(c, "/study/test-deck")
    assert q["scope"] == ["openid email profile"] and q["code_challenge_method"] == ["S256"]
    assert q["redirect_uri"] == ["http://localhost:8000/auth/google/callback"]
    r = c.get("/auth/google/callback", params={"state": q["state"][0], "code": "abc"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/study/test-deck"
    assert sent["body"]["code_verifier"][0] and sent["body"]["grant_type"] == ["authorization_code"]
    me = c.get("/api/me").json()
    assert me["signed_in"] and me["email"] == "buyer@example.com"


def test_google_rejects_wrong_state_and_bad_tokens(google):
    c, _, claims = google
    q = start(c)
    assert c.get("/auth/google/callback", params={"state": "forged", "code": "abc"}).status_code == 400
    claims["aud"] = "someone-else"
    assert c.get("/auth/google/callback", params={"state": q["state"][0], "code": "abc"}).status_code == 400
    assert not c.get("/api/me").json()["signed_in"]


def test_google_callback_without_flow_cookie(google):
    c, _, _ = google
    assert c.get("/auth/google/callback", params={"state": "x", "code": "y"}).status_code == 400


def test_google_off_without_client_id(client):
    c, _ = client
    assert c.get("/auth/google", follow_redirects=False).status_code == 404
    assert "isn't switched on yet" in c.get("/signin").text


def test_signin_page_shows_google_button(google):
    c, _, _ = google
    assert "Continue with Google" in c.get("/signin").text


def test_signed_in_checkout_puts_order_in_account(google, monkeypatch):
    c, _, _ = google
    q = start(c)
    c.get("/auth/google/callback", params={"state": q["state"][0], "code": "abc"})
    captured = {}

    async def create(**kw):
        captured.update(kw)
        return stripe.checkout.Session.construct_from({"id": "cs_acc", "url": "https://checkout.stripe.com/x"}, "k")
    monkeypatch.setattr(stripe.checkout.Session, "create_async", create)
    c.post("/checkout", data={"slug": "test-deck", "consent": "yes"}, follow_redirects=False)
    assert captured["client_reference_id"].isdigit()

    session = stripe.checkout.Session.construct_from({
        "id": "cs_acc", "payment_status": "paid", "metadata": {"slug": "test-deck"},
        "client_reference_id": captured["client_reference_id"],
        "customer_details": {"email": "different@example.com"}, "amount_total": 1000, "currency": "usd",
        "line_items": {"data": [{"price": {"id": "price_test"}}]}}, "k")

    async def retrieve(*a, **k):
        return session
    monkeypatch.setattr(stripe.checkout.Session, "retrieve_async", retrieve)
    event = {"type": "checkout.session.completed", "data": {"object": {"id": "cs_acc"}}}
    monkeypatch.setattr(stripe.Webhook, "construct_event", lambda *a, **k: event)
    assert c.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "x"}).status_code == 200
    assert c.get("/api/me").json()["decks"] == ["test-deck"]


def test_guest_checkout_lands_in_matching_verified_account(google, monkeypatch):
    c, _, _ = google
    q = start(c)
    c.get("/auth/google/callback", params={"state": q["state"][0], "code": "abc"})
    from app import accounts, db
    import asyncio
    order, _ = asyncio.run(db.create_order_if_new("cs_guest", "test-deck", "BUYER@example.com", 1000, "usd"))
    asyncio.run(accounts.attach_order(order["id"], None, "BUYER@example.com"))
    assert c.get("/api/me").json()["decks"] == ["test-deck"]
