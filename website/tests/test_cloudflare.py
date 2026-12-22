"""Checks for the Cloudflare Workers build. The Worker itself runs in CI's
`worker-smoke` job (pywrangler dev); these cover what plain Python can check."""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

import stripe

ROOT = Path(__file__).resolve().parent.parent


class FakeStatement:
    """Mimics a D1 prepared statement as the Python Workers SDK presents it."""

    def __init__(self, conn, sql, params=()):
        self.conn, self.sql, self.params = conn, sql, params

    def bind(self, *params):
        return FakeStatement(self.conn, self.sql, params)

    async def run(self):
        cur = self.conn.execute(self.sql, self.params)
        self.conn.commit()
        return {"meta": {"changes": cur.rowcount}, "success": True}

    async def first(self):
        row = self.conn.execute(self.sql, self.params).fetchone()
        return dict(row) if row else None

    async def all(self):
        return {"results": [dict(r) for r in self.conn.execute(self.sql, self.params)]}


class FakeD1:
    def __init__(self, conn):
        self.conn = conn

    def prepare(self, sql):
        return FakeStatement(self.conn, sql)


class AttrDict(dict):
    __getattr__ = dict.__getitem__


def test_d1_store_round_trip(tmp_path):
    import sqlite3
    sys.path.insert(0, str(ROOT))
    from app import storage

    conn = sqlite3.connect(tmp_path / "d1.db")
    conn.row_factory = sqlite3.Row
    conn.executescript((ROOT / "migrations" / "0001_orders.sql").read_text())
    store = storage.D1Store(FakeD1(conn))

    async def go():
        sql = """INSERT OR IGNORE INTO orders (session_id, product_slug, email, download_token,
                 expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?)"""
        assert await store.run(sql, ("cs_1", "d", None, "tok", "2099-01-01T00:00:00+00:00", "now")) == 1
        assert await store.run(sql, ("cs_1", "d", None, "tok2", "x", "now")) == 0
        row = await store.one("SELECT * FROM orders WHERE session_id = ?", ("cs_1",))
        assert row["email"] is None and row["download_token"] == "tok"
        assert await store.one("SELECT * FROM orders WHERE session_id = ?", ("nope",)) is None
        assert len(await store.all("SELECT * FROM orders")) == 1

    asyncio.run(go())


def test_migration_matches_local_schema():
    sys.path.insert(0, str(ROOT))
    from app import db
    norm = lambda s: [l.split("--")[0].strip() for l in s.splitlines() if l.split("--")[0].strip()]  # noqa: E731
    assert norm(db.SCHEMA) == norm((ROOT / "migrations" / "0001_orders.sql").read_text())


def test_built_worker_app_renders_from_bundle(tmp_path):
    """Build the Worker, then load its app package (templates and catalog from
    _bundle.py, no file access) and render pages with a SQLite stand-in for D1."""
    subprocess.run([sys.executable, str(ROOT / "scripts" / "build_worker.py"),
                    "--var", "SITE_URL=https://shop.example.workers.dev"], check=True)
    src = ROOT / "build" / "worker" / "src"
    config = json.loads((ROOT / "build" / "worker" / "wrangler.jsonc").read_text())
    assert config["vars"]["SITE_URL"] == "https://shop.example.workers.dev"
    assert (ROOT / "build" / "worker" / "public" / "static" / "style.css").is_file()

    script = f"""
import sys, asyncio
sys.path.insert(0, {str(src)!r})
from app import main, storage, config
assert main.ON_WORKERS
config.load({{"SITE_URL": "https://shop.example.workers.dev"}})
main.configure()
storage.store = storage.SQLiteStore({str(tmp_path / 'w.db')!r})
storage.store.executescript(open({str(ROOT / 'migrations' / '0001_orders.sql')!r}).read())
from fastapi.testclient import TestClient
c = TestClient(main.app)
home = c.get("/")
assert home.status_code == 200 and "Cantonese" in home.text, home.text[:300]
assert 'href="https://shop.example.workers.dev/"' in home.text
assert 'id="credits"' in c.get("/decks/tagalog-core-2000").text
assert c.get("/download/nope").status_code == 404
assert c.get("/static/style.css").status_code == 404  # served by Cloudflare, not the app
r = c.post("/checkout", data={{"slug": "tagalog-core-2000"}})
assert r.status_code == 409, r.status_code  # Coming soon
print("ok")
"""
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=tmp_path)
    assert out.returncode == 0, out.stderr
    assert "ok" in out.stdout


def test_checkout_and_webhook_off_without_stripe_keys(client, monkeypatch):
    c, main = client
    monkeypatch.setattr(main.config, "STRIPE_SECRET_KEY", "")
    monkeypatch.setattr(main.config, "STRIPE_WEBHOOK_SECRET", "")
    monkeypatch.setattr(stripe.checkout.Session, "create_async",
                        lambda **kw: (_ for _ in ()).throw(AssertionError("must not call Stripe")))
    assert c.post("/checkout", data={"slug": "test-deck", "consent": "yes"}).status_code == 503
    assert c.post("/webhooks/stripe", content=b"{}", headers={"stripe-signature": "x"}).status_code == 503
