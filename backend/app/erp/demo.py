from ..schemas import (ArticleDetail, ArticleSpec, ArticleSummary, MachineLoad, Packaging, ProductionOrder, SupplierItem,
                       SupplierSummary)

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
        packaging=Packaging(unit="VERP", quantity=500, gross_weight=6.5, net_weight=6.0),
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


_SUPPLIERS = [SupplierSummary(supplier_num="1001", name="Silver Plastics GmbH"),
              SupplierSummary(supplier_num="1002", name="Karton NV")]
_SUPPLIER_ITEMS = {
    "1001": [
        SupplierItem(item_num="DEMO-1001", description="PP bakje 500 ml transparant", supplier_item_num="SP-500",
                     supplier_description="PP tray 500ml", groups=["VERP", "PP", "", ""]),
        SupplierItem(item_num="DEMO-1002", description="PET folie 40 micron", supplier_item_num="SP-F40",
                     supplier_description="PET film", groups=["VERP", "PET", "", ""]),
    ],
    "1002": [SupplierItem(item_num="DEMO-2001", description="Kartonnen doos 40x30x20", groups=["VERP", "KARTON", "", ""])],
}


class DemoErp:
    """Vaste testgegevens, zodat de app werkt zonder verbinding met het ERP."""

    name = "demo"

    def search_articles(self, query: str, limit: int = 50) -> list[ArticleSummary]:
        q = query.strip().upper()
        hits = [
            a for a in _ARTICLES if not q or q in a.item_num.upper() or q in a.description.upper()
        ]
        return [ArticleSummary(**a.model_dump(include=set(ArticleSummary.model_fields))) for a in hits[:limit]]

    def article_index(self) -> list[tuple[str, str]]:
        return [(a.item_num, a.groups[0]) for a in _ARTICLES]

    def group_names(self) -> dict[str, str]:
        return {"VERP": "Verpakking"}

    def describe_items(self, item_nums: list[str]) -> dict[str, str]:
        return {a.item_num: a.description for a in _ARTICLES if a.item_num in item_nums}

    def production_orders(self, date_from, date_to) -> list[ProductionOrder]:
        from datetime import date, timedelta

        today = date.today()
        orders = []
        for i, (offset, item, qty, done) in enumerate([
            (-3, "DEMO-1001", 20000, 12000), (-1, "DEMO-2001", 5000, 5000), (0, "DEMO-1001", 30000, 0),
            (0, "DEMO-1002", 1200, 400), (1, "DEMO-2001", 8000, 0), (2, "DEMO-1001", 25000, 0),
            (4, "DEMO-1002", 900, 0), (8, "DEMO-1001", 40000, 0),
        ]):
            day = today + timedelta(days=offset)
            if date_from <= day <= date_to:
                orders.append(ProductionOrder(
                    order_num=str(7000 + i), item_num=item, status="K" if done >= qty else "P", plan_date=day,
                    plan_week=day.isocalendar().week, plan_qty=qty, done_qty=done, unit="ST",
                    finish_date=day if done >= qty else None, customer_order=str(55100 + i) if i % 2 else "",
                ))
        return orders

    def machine_load(self, date_from, date_to) -> list[MachineLoad]:
        from datetime import timedelta

        out = []
        day = date_from
        while day <= date_to:
            if day.weekday() < 5:
                for n, machine in enumerate(["THERMO1", "THERMO2", "SNIJ1"]):
                    out.append(MachineLoad(day=day, machine=machine, available=16,
                                           planned=[18, 11, 6][n] if day.weekday() % 2 == 0 else [12, 15, 4][n]))
            day += timedelta(days=1)
        return out

    def get_article(self, item_num: str) -> ArticleDetail | None:
        return next((a for a in _ARTICLES if a.item_num == item_num), None)

    def search_suppliers(self, query: str, limit: int = 50) -> list[SupplierSummary]:
        q = query.strip().upper()
        return [s for s in _SUPPLIERS if not q or q in s.name.upper() or q == s.supplier_num][:limit]

    def supplier_items(self, supplier_num: str) -> list[SupplierItem]:
        return list(_SUPPLIER_ITEMS.get(supplier_num, []))

    def ping(self) -> None:
        return None
