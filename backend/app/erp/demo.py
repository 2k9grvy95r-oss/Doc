from ..schemas import ArticleDetail, ArticleSpec, ArticleSummary, Packaging

_ARTICLES = [
    ArticleDetail(
        item_num="DEMO-1001",
        description="PP bakje 500 ml transparant",
        description2="Demo-artikel",
        groups=["VERP", "PP", "", ""],
        stock_unit="ST",
        weight=0.012,
        origin_country="BE",
        ean_codes=["5400000000017"],
        specifications=[
            ArticleSpec(
                spec_id="1", name="Materiaal", value="PP",
                names={"nl": "Materiaal", "fr": "Matériau", "en": "Material"},
                values={"nl": "PP", "fr": "PP", "en": "PP"},
            ),
            ArticleSpec(
                spec_id="2", name="Voedselgeschiktheid", value="Wel voedselgeschikt",
                names={"nl": "Voedselgeschiktheid", "fr": "Contact alimentaire", "en": "Food contact"},
                values={"nl": "Wel voedselgeschikt", "fr": "Apte au contact alimentaire", "en": "Suitable for food contact"},
            ),
        ],
        descriptions={"nl": "PP bakje 500 ml transparant", "fr": "Barquette PP 500 ml transparente", "en": "PP tray 500 ml transparent"},
        packaging=Packaging(unit="DOOS", quantity=500, gross_weight=6.5, net_weight=6.0),
    ),
    ArticleDetail(
        item_num="DEMO-1002",
        description="PET folie 40 micron",
        description2="Demo-artikel",
        groups=["VERP", "PET", "", ""],
        stock_unit="M2",
        weight=None,
        origin_country="DE",
        ean_codes=[],
        specifications=[
            ArticleSpec(spec_id="1", name="Materiaal", value="PET"),
            ArticleSpec(spec_id="2", name="Voedselgeschiktheid", value="Wel voedselgeschikt"),
        ],
    ),
    ArticleDetail(
        item_num="DEMO-2001",
        description="Kartonnen doos 40x30x20",
        groups=["VERP", "KARTON", "", ""],
        stock_unit="ST",
        specifications=[ArticleSpec(spec_id="2", name="Voedselgeschiktheid", value="Niet voedingsgeschikt")],
    ),
]


class DemoErp:
    """Vaste testgegevens, zodat de app werkt zonder verbinding met het ERP."""

    name = "demo"

    def search_articles(self, query: str, limit: int = 50) -> list[ArticleSummary]:
        q = query.strip().upper()
        hits = [
            a for a in _ARTICLES if not q or q in a.item_num.upper() or q in a.description.upper()
        ]
        return [ArticleSummary(**a.model_dump(include=set(ArticleSummary.model_fields))) for a in hits[:limit]]

    def get_article(self, item_num: str) -> ArticleDetail | None:
        return next((a for a in _ARTICLES if a.item_num == item_num), None)

    def ping(self) -> None:
        return None
