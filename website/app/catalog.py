"""Product catalog, loaded from catalog.json.

Each product maps a URL slug to a Stripe Price ID and a private .apkg file.
Prices themselves live in Stripe; the catalog only holds display info.
A product with no stripe_price_id is listed as "Coming soon" and can't be bought.
"""
import json
from dataclasses import dataclass, field

from . import config


@dataclass(frozen=True)
class Product:
    slug: str
    language: str
    product: str  # e.g. "Core 2000", matching decks/pipeline (brand.deck_title)
    tagline: str
    description: str
    file: str  # file name inside FILES_DIR, as built by the pipeline (brand.file_name)
    stripe_price_id: str = ""
    price_display: str = ""
    card_count: int = 0
    script_note: str = ""
    features: list[str] = field(default_factory=list)
    sample_sentence: dict = field(default_factory=dict)  # {"before","word","after","translation"}
    screenshots: list[str] = field(default_factory=list)  # paths under /static
    preview_cards: list[dict] = field(default_factory=list)  # from previews/<slug>.json

    @property
    def name(self) -> str:
        return f"{self.language} - {self.product}"

    @property
    def hero_card(self) -> dict:
        """The tap-to-reveal card: a real card if previews exist, else the catalog sample."""
        if self.preview_cards:
            return self.preview_cards[0]
        s = self.sample_sentence
        return {"before": s["before"], "blank": s["word"], "after": s["after"],
                "translation": s["translation"]} if s else {}

    @property
    def available(self) -> bool:
        return bool(self.stripe_price_id)


def load_catalog() -> dict[str, Product]:
    with open(config.CATALOG_PATH, encoding="utf-8") as f:
        raw = json.load(f)
    products = {}
    for item in raw["products"]:
        preview = config.PREVIEWS_DIR / f"{item['slug']}.json"
        if preview.is_file():
            item = {**item, "preview_cards": json.loads(preview.read_text(encoding="utf-8"))["cards"]}
        p = Product(**item)
        products[p.slug] = p
    return products


CATALOG = load_catalog()


def by_price_id(price_id: str) -> Product | None:
    if not price_id:
        return None
    return next((p for p in CATALOG.values() if p.stripe_price_id == price_id), None)
