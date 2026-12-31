"""Product catalog, loaded from catalog.json.

Each product maps a URL slug to a Stripe Price ID and a private .apkg file.
Prices themselves live in Stripe; the catalog only holds display info.
A product with no stripe_price_id is listed as "Coming soon" and can't be bought.
"""
import json
from datetime import date, datetime, timedelta, timezone
from dataclasses import dataclass, field

from . import config


HERO_CARDS = 3  # sample cards on the felt of each deck page; the rest go in "More cards"
STUDY_SAMPLE = 10  # cards anyone can try on the study page without owning the deck


@dataclass(frozen=True)
class Product:
    slug: str
    language: str
    product: str  # e.g. "Core 2000", matching decks/pipeline (brand.deck_title)
    tagline: str
    description: str
    file: str  # file name inside FILES_DIR, as built by the pipeline (brand.file_name)
    stripe_price_id: str = ""  # filled in at deploy by scripts/stripe_prices.py, never in catalog.json
    price_display: str = ""
    ready: bool = False  # a native speaker has reviewed the deck, so it may go on sale
    price_cents: int = 0  # CAD; with ready, the deploy creates the Stripe price for it
    card_count: int = 0
    script_note: str = ""
    features: list[str] = field(default_factory=list)
    sample_sentence: dict = field(default_factory=dict)  # {"before","word","after","translation"}
    # Pictures of the deck in the Anki app, paths under /static: question, answer, deck list (scripts/anki_shots.py)
    screenshots: list[str] = field(default_factory=list)
    preview_cards: list[dict] = field(default_factory=list)  # from previews/<slug>.json
    sample_cards: list[dict] = field(default_factory=list)  # previews/<slug>.json "sample", for the study page
    # The deck's own words for each set in SAMPLE_MEANINGS, in the same order, shown on the home page's deck rows
    sample_words: list[list[str]] = field(default_factory=list)
    # Other names people may type in the home page's deck search: "Filipino" for Tagalog, the language's own name, places.
    # Optional: the language and product are always searched.
    search_terms: list[str] = field(default_factory=list)
    credits: dict = field(default_factory=dict)  # from credits/<slug>.json: where the deck's content comes from
    hidden: bool = False  # left off the home page and sitemap, and not indexed

    @property
    def name(self) -> str:
        return f"{self.language} - {self.product}"

    @property
    def search_text(self) -> str:
        """What the deck search on the home page looks through (static/deck-search.js)."""
        return " ".join([self.language, self.product, *self.search_terms])

    @property
    def hero_card(self) -> dict:
        """The tap-to-reveal card: a real card if previews exist, else the catalog sample."""
        if self.preview_cards:
            return self.preview_cards[0]
        s = self.sample_sentence
        return {"before": s["before"], "blank": s["word"], "after": s["after"],
                "translation": s["translation"]} if s else {}

    @property
    def hero_cards(self) -> list[dict]:
        """The sample cards on the felt of the deck page (up to three, stepped through with arrows)."""
        if self.preview_cards:
            return self.preview_cards[:HERO_CARDS]
        return [self.hero_card] if self.hero_card else []

    @property
    def study_sample(self) -> list[dict]:
        """The free sample on the study page: the previews file's "sample" (written by
        scripts/make_previews.py), else the deck page's cards, at most STUDY_SAMPLE."""
        cards = self.sample_cards or self.preview_cards or ([self.hero_card] if self.hero_card else [])
        return cards[:STUDY_SAMPLE]

    @property
    def available(self) -> bool:
        return bool(self.stripe_price_id)


def _read_dir(path) -> dict[str, str]:
    return {f.stem: f.read_text(encoding="utf-8") for f in path.glob("*.json")} if path.is_dir() else {}


def load_catalog() -> dict[str, Product]:
    try:  # On Cloudflare Workers, catalog and previews are bundled into a module.
        from . import _bundle

        raw, previews, credits = json.loads(_bundle.CATALOG), _bundle.PREVIEWS, _bundle.CREDITS
    except ImportError:
        with open(config.CATALOG_PATH, encoding="utf-8") as f:
            raw = json.load(f)
        previews, credits = _read_dir(config.PREVIEWS_DIR), _read_dir(config.CREDITS_DIR)
    products = {}
    for item in raw["products"]:
        if item["slug"] in previews:
            data = json.loads(previews[item["slug"]])
            item = {**item, "preview_cards": data["cards"], "sample_cards": data.get("sample", [])}
        if item["slug"] in credits:
            item = {**item, "credits": json.loads(credits[item["slug"]])}
        p = Product(**item)
        products[p.slug] = p
    return products


# Every deck row on the home page shows its words for the same meanings, so visitors can compare
# languages at a glance. The home page reel shows one set at a time and moves on to the next every few
# steps. Each catalog entry's sample_words has one list per set, in this order (a test checks).
SAMPLE_MEANINGS = (
    ("eat", "water", "friend", "tomorrow", "good"),
    ("buy", "money", "today", "work", "car"),
    ("read", "book", "house", "sleep", "night"),
    ("go", "see", "rain", "father", "hot"),
)


# Slug and file of the hidden CA$1 product used to test the whole purchase flow.
TEST_SLUG = "test-purchase"
TEST_FILE = "cloze-enough-test-download.txt"


def test_product(price_id: str) -> Product:
    return Product(
        slug=TEST_SLUG,
        language="Test",
        product="Test purchase",
        tagline="A hidden product for testing checkout, the webhook and downloads.",
        description="Only shown while Stripe is in test mode. Pay with card 4242 4242 4242 4242, "
                    "any future expiry date and any CVC. The download is a small text file.",
        file=TEST_FILE,
        stripe_price_id=price_id,
        price_display="CA$1.00 (test)",
        sample_sentence={"before": "This is only a ", "word": "test", "after": ".",
                         "translation": "This is only a test."},
        hidden=True,
    )


CATALOG = load_catalog()


# BCP 47 tags for each catalog language, so the study page's tiles pick the right font and voice.
LANG_TAGS = {
    "Cantonese": "zh-HK", "Mandarin": "zh-CN", "Japanese": "ja", "Korean": "ko", "Tagalog": "tl",
    "Vietnamese": "vi", "Spanish": "es", "French": "fr", "German": "de", "Portuguese": "pt",
    "Italian": "it", "Dutch": "nl", "Swedish": "sv", "Russian": "ru", "Ukrainian": "uk", "Polish": "pl",
    "Turkish": "tr", "Indonesian": "id", "Greek": "el", "Swahili": "sw", "Czech": "cs", "Bengali": "bn",
    "Romanian": "ro", "Tamil": "ta", "Hungarian": "hu",
}


def pile_words() -> list[dict]:
    """The tiles shuffled on the study page when switching decks: every listed deck's language,
    its BCP 47 tag and its home-page sample words (the same meanings in every language)."""
    return [{"slug": p.slug, "language": p.language, "lang": LANG_TAGS.get(p.language, ""),
             "words": [w for row in p.sample_words for w in row]}
            for p in CATALOG.values() if not p.hidden and p.sample_words]

def load_daily() -> list[dict]:
    """The rotating sentences on the felt at the top of the home page (previews/daily.json,
    written by scripts/make_daily.py). Empty if there is none."""
    try:
        from . import _bundle

        raw = _bundle.PREVIEWS.get("daily")
    except ImportError:
        path = config.PREVIEWS_DIR / "daily.json"
        raw = path.read_text(encoding="utf-8") if path.is_file() else None
    return json.loads(raw)["days"] if raw else []


DAILY = load_daily()


def daily_card(day: date | None = None) -> dict:
    """Today's sentence: one per day, in order, starting again after the last."""
    if not DAILY:
        return {}
    day = day or (datetime.now(timezone.utc) - timedelta(hours=8)).date()  # days turn over at midnight Pacific
    return DAILY[day.toordinal() % len(DAILY)]


def refresh() -> None:
    """Rebuild CATALOG in place (other modules import it by name). Adds the hidden
    test product only when TEST_PRICE_ID is set and Stripe is in test mode."""
    products = load_catalog()
    if config.TEST_PRICE_ID and config.STRIPE_SECRET_KEY.startswith("sk_test_"):
        products[TEST_SLUG] = test_product(config.TEST_PRICE_ID)
    CATALOG.clear()
    CATALOG.update(products)


def by_price_id(price_id: str) -> Product | None:
    if not price_id:
        return None
    return next((p for p in CATALOG.values() if p.stripe_price_id == price_id), None)
