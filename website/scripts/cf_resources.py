"""Find (or create) the Cloudflare resources the shop needs, for the deploy workflow.

Needs CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID in the environment.
Prints NAME=value lines (D1_ID, KV_ID, SITE_URL) for $GITHUB_ENV. Safe to run on
every deploy: existing resources are reused, never replaced or deleted.

    python scripts/cf_resources.py >> "$GITHUB_ENV"
"""
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.cloudflare.com/client/v4"
WORKER = os.environ.get("WORKER_NAME", "cloze-enough")
D1_NAME = "cloze-enough-orders"
KV_TITLE = "cloze-enough-decks"
# Used only if the account has no workers.dev subdomain yet.
WANTED_SUBDOMAIN = os.environ.get("WORKERS_SUBDOMAIN", "clozeenough")


def call(method, path, body=None):
    req = urllib.request.Request(
        f"{API}/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}{path}",
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}",
                 "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        if e.code == 404 and method == "GET":
            return None
        sys.exit(f"Cloudflare API {method} {path} failed ({e.code}): {detail}")


def log(msg):
    print(msg, file=sys.stderr)


def main():
    dbs = call("GET", f"/d1/database?name={D1_NAME}") or []
    db = next((d for d in dbs if d["name"] == D1_NAME), None)
    if db is None:
        log(f"Creating D1 database {D1_NAME}")
        db = call("POST", "/d1/database", {"name": D1_NAME})
    d1_id = db.get("uuid") or db.get("id")

    namespaces = call("GET", "/storage/kv/namespaces?per_page=100") or []
    kv = next((n for n in namespaces if n["title"] == KV_TITLE), None)
    if kv is None:
        log(f"Creating KV namespace {KV_TITLE}")
        kv = call("POST", "/storage/kv/namespaces", {"title": KV_TITLE})

    sub = (call("GET", "/workers/subdomain") or {}).get("subdomain")
    if not sub:
        log(f"Registering workers.dev subdomain {WANTED_SUBDOMAIN}")
        sub = call("PUT", "/workers/subdomain", {"subdomain": WANTED_SUBDOMAIN})["subdomain"]

    site_url = os.environ.get("SITE_URL") or f"https://{WORKER}.{sub}.workers.dev"
    print(f"D1_ID={d1_id}")
    print(f"KV_ID={kv['id']}")
    print(f"SITE_URL={site_url}")


if __name__ == "__main__":
    main()
