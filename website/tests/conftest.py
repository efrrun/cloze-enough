import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    files = tmp_path / "files"
    files.mkdir()
    (files / "test-deck.apkg").write_bytes(b"fake apkg")
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"products": [
        {"slug": "test-deck", "language": "Testish", "product": "Core 2000", "tagline": "t",
         "description": "d", "price_display": "$10", "stripe_price_id": "price_test",
         "file": "test-deck.apkg",
         "sample_sentence": {"before": "a ", "word": "word", "after": " here", "translation": "x"}},
        {"slug": "soon-deck", "language": "Laterish", "product": "Core 2000", "tagline": "t",
         "description": "d", "file": "soon.apkg"},
    ]}))
    os.environ.update({
        "STRIPE_SECRET_KEY": "sk_test_dummy",
        "STRIPE_WEBHOOK_SECRET": "whsec_dummy",
        "DB_PATH": str(tmp_path / "shop.db"),
        "FILES_DIR": str(files),
        "CATALOG_PATH": str(catalog),
        "MAX_DOWNLOADS": "2",
        "RESEND_API_KEY": "",
    })
    # Re-import the app fresh so it picks up this test's settings.
    for mod in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    from fastapi.testclient import TestClient
    import app.main as main
    yield TestClient(main.app), main
