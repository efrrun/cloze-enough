"""Find or create the Stripe product and price for every deck that is on sale.

Used by the deploy workflow, so nobody has to copy price IDs into catalog.json by hand.

    STRIPE_SECRET_KEY=sk_live_... python scripts/stripe_prices.py OUT_CATALOG [--allow-test]

A deck is on sale when its catalog.json entry has "ready": true (a native speaker has
reviewed it) and a "price_cents" above zero. For each such deck this script makes sure
Stripe has:
  - a product with the fixed ID "cloze-enough-<slug>", named "Cloze Enough: <Language> - <Product>",
    with the tax code in TAX_CODE (Stripe Managed Payments needs an eligible code), and
  - an active one-time CAD price with lookup key "cloze-enough:<slug>:<cents>:cad".
Changing price_cents makes a new price (and lookup key) on the same product; the old price
stays in Stripe so old orders still map, but the site only sells the new one.

It then writes a copy of catalog.json to OUT_CATALOG with stripe_price_id and price_display
filled in for those decks, for build_worker.py --catalog to bundle. catalog.json itself
never holds price IDs, so the repo has no mode-specific IDs in it.

Only a live key puts decks on sale. With a test key (sk_test_/rk_test_) it writes the
catalog unchanged, so the public site never shows Buy buttons that lead to a sandbox
checkout, unless --allow-test is given (for local test purchases with catalog.local.json).
Prints what it did, never the key.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.stripe.com/v1"
ROOT = Path(__file__).resolve().parent.parent
CURRENCY = "cad"
# "Digital other news or documents - downloadable - non subscription - with permanent rights".
# Ethan to confirm (alternatives: txcd_10302000 digital books, txcd_10202001 educational software).
TAX_CODE = "txcd_10503000"


def call(method: str, path: str, data: list[tuple[str, str]] | None = None) -> dict:
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(f"{API}{path}", data=body, method=method)
    req.add_header("Authorization", f"Bearer {os.environ['STRIPE_SECRET_KEY']}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def is_live(key: str) -> bool:
    return key.startswith(("sk_live_", "rk_live_"))


def price_display(cents: int) -> str:
    return f"CA${cents // 100}" if cents % 100 == 0 else f"CA${cents / 100:.2f}"


def on_sale(item: dict) -> bool:
    return bool(item.get("ready")) and int(item.get("price_cents") or 0) > 0


def lookup_key(slug: str, cents: int) -> str:
    return f"cloze-enough:{slug}:{cents}:{CURRENCY}"


def ensure_product(item: dict) -> str:
    pid = f"cloze-enough-{item['slug']}"
    name = f"Cloze Enough: {item['language']} - {item['product']}"
    try:
        prod = call("GET", f"/products/{pid}")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        call("POST", "/products", [("id", pid), ("name", name), ("tax_code", TAX_CODE),
                                   ("description", item.get("tagline", "")),
                                   ("metadata[slug]", item["slug"])])
        print(f"  created product {pid}")
        return pid
    if not prod.get("active") or prod.get("name") != name:
        call("POST", f"/products/{pid}", [("active", "true"), ("name", name)])
        print(f"  updated product {pid}")
    return pid


def ensure_price(item: dict) -> str:
    cents = int(item["price_cents"])
    key = lookup_key(item["slug"], cents)
    query = urllib.parse.urlencode([("lookup_keys[]", key), ("active", "true"), ("limit", "1")])
    found = call("GET", f"/prices?{query}")["data"]
    if found:
        return found[0]["id"]
    product = ensure_product(item)
    price = call("POST", "/prices", [("product", product), ("currency", CURRENCY),
                                     ("unit_amount", str(cents)), ("lookup_key", key),
                                     ("metadata[slug]", item["slug"])])
    call("POST", f"/products/{product}", [("default_price", price["id"])])
    print(f"  created price {price['id']} ({price_display(cents)}) for {item['slug']}")
    return price["id"]


def fill(catalog: dict, price_for) -> dict:
    """A copy of the catalog with price IDs filled in for every deck on sale."""
    out = {**catalog, "products": []}
    for item in catalog["products"]:
        item = dict(item)
        if on_sale(item):
            item["stripe_price_id"] = price_for(item)
            item["price_display"] = price_display(int(item["price_cents"]))
        out["products"].append(item)
    return out


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    out_path = Path(args[0])
    catalog = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))
    key = os.environ.get("STRIPE_SECRET_KEY", "")
    ready = [p["slug"] for p in catalog["products"] if on_sale(p)]
    if not key:
        print("No Stripe key: no deck goes on sale.")
    elif not is_live(key) and "--allow-test" not in sys.argv:
        print(f"Stripe key is a test key: {len(ready)} ready deck(s) stay Coming soon until a live key is set.")
    else:
        catalog = fill(catalog, ensure_price)
        print(f"{len(ready)} deck(s) on sale: {', '.join(ready) or 'none'}")
    out_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
