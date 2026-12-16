"""Make sure Stripe sends checkout events to the live site's webhook.

Used by the deploy workflow, so nobody has to copy a webhook signing secret by hand.

    STRIPE_SECRET_KEY=sk_... python scripts/stripe_webhook.py ensure SITE_URL SECRET_FILE [--recreate]
    STRIPE_SECRET_KEY=sk_... python scripts/stripe_webhook.py delete SITE_URL

ensure: if no endpoint points at SITE_URL/webhooks/stripe (or --recreate is given,
because the Worker lost its copy of the secret), creates one and writes its
signing secret to SECRET_FILE for the workflow to store as a Worker secret.
Stripe only reveals a signing secret when the endpoint is created, which is why
a missing secret means recreating the endpoint. Prints what it did, never the secret.

delete: removes every endpoint for that URL (used if storing the secret failed).
"""
import json
import os
import sys
import urllib.parse
import urllib.request

API = "https://api.stripe.com/v1"
MARK = "secret_on_worker"  # metadata on endpoints whose signing secret the deploy stored on the Worker
EVENTS = [
    "checkout.session.completed",
    "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed",
]


def call(method: str, path: str, data: list[tuple[str, str]] | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(f"{API}{path}", data=body, method=method)
    req.add_header("Authorization", f"Bearer {os.environ['STRIPE_SECRET_KEY']}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def endpoints_for(url: str) -> list[dict]:
    found, after = [], None
    while True:
        query = "?limit=100" + (f"&starting_after={after}" if after else "")
        page = call("GET", f"/webhook_endpoints{query}")
        found += [e for e in page["data"] if e["url"] == url]
        if not page.get("has_more"):
            return found
        after = page["data"][-1]["id"]


def webhook_url(site_url: str) -> str:
    return site_url.rstrip("/") + "/webhooks/stripe"


def ensure(site_url: str, secret_file: str, recreate: bool) -> None:
    url = webhook_url(site_url)
    existing = endpoints_for(url)
    # Only an endpoint this script made has its secret on the Worker. One made by hand (or in the
    # other Stripe mode, before a switch from a test key to a live key) can't be verified by the
    # Worker, so replace it.
    if any(e.get("metadata", {}).get(MARK) != "1" for e in existing):
        recreate = True
    if existing and not recreate:
        for e in existing:
            missing = sorted(set(EVENTS) - set(e["enabled_events"]))
            if missing or e["status"] != "enabled":
                call("POST", f"/webhook_endpoints/{e['id']}",
                     [("disabled", "false")] + [("enabled_events[]", ev) for ev in EVENTS])
                print(f"Updated webhook endpoint {e['id']}")
        print(f"Webhook endpoint already set up for {url}")
        return
    for e in existing:
        call("DELETE", f"/webhook_endpoints/{e['id']}")
        print(f"Deleted webhook endpoint {e['id']} (the Worker doesn't hold its secret)")
    created = call("POST", "/webhook_endpoints", [
        ("url", url),
        ("description", "Cloze Enough shop: deliver decks after payment"),
        (f"metadata[{MARK}]", "1"),
        *[("enabled_events[]", ev) for ev in EVENTS],
    ])
    fd = os.open(secret_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(created["secret"])
    print(f"Created webhook endpoint {created['id']} for {url}")


def delete(site_url: str) -> None:
    for e in endpoints_for(webhook_url(site_url)):
        call("DELETE", f"/webhook_endpoints/{e['id']}")
        print(f"Deleted webhook endpoint {e['id']}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) >= 3 and args[0] == "ensure":
        ensure(args[1], args[2], "--recreate" in args[3:])
    elif len(args) == 2 and args[0] == "delete":
        delete(args[1])
    else:
        sys.exit(__doc__)
