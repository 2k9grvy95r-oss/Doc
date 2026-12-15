from .base import normalize_vat
from ..schemas import (PurchaseRecord, SaleRecord, OpenPoLine, PurchaseOrder, PurchaseOrderLine, ArticleDetail, ArticleSpec, ArticleSummary, MachineLoad, OpenProductionOrder, PurchaseLine, OrderComponent, Packaging, PoDetail, PoLineDetail, ProductionOrder, Reception, ReceptionLine, SupplierItem,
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


from .demo_sales import DemoSalesMixin


class DemoErp(DemoSalesMixin):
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

    def open_production_orders(self) -> list[OpenProductionOrder]:
        from datetime import date, timedelta

        today = date.today()
        rows = [
            ("32915", "DEMO-1001", "50", 810000, 378000, "CROU 7w", -204, 0, ["GR00262", "GR00024"]),
            ("32237", "DEMO-1001", "50", 900000, 330000, "Pitmann", -179, 14, ["GR01962", "GR00025"]),
            ("32908", "DEMO-1002", "40", 200000, 0, "LL", -69, 29, ["GR01962"]),
            ("32989", "DEMO-2001", "50", 1008000, 612000, "Crelem", -83, 36, ["GR01920", "GR00021"]),
            ("33107", "DEMO-1002", "40", 60000, 0, "Bakkerij Peeters", -10, 7, ["GR01501"]),
        ]
        out = []
        for i, (num, item, stat, qty, done, cust, rec, dlv, comps) in enumerate(rows):
            out.append(OpenProductionOrder(
                order_num=num, item_num=item, status=stat, order_date=today + timedelta(days=rec + 2),
                plan_date=today + timedelta(days=dlv - 10), plan_qty=qty, done_qty=done, unit="ST", mnf_type="TN",
                customer_order=str(55200 + i), order_line=1, customer_num=str(1000 + i), customer_name=cust,
                received_date=today + timedelta(days=rec), delivery_date=today + timedelta(days=dlv), delivery_qty=qty,
                components=[OrderComponent(item_num=c, quantity=qty / 1000 * (8 if c < "GR01" else 3), unit="KG")
                            for c in comps],
            ))
        return out

    def open_purchase_lines(self, item_nums: list[str]) -> list[PurchaseLine]:
        from datetime import date, timedelta

        today = date.today()
        lines = [PurchaseLine(po_num="90080", line=1, supplier_name="Pöls", item_num="GR01962", quantity=10000,
                              delivered=0, unit="KG", po_date=today - timedelta(days=12),
                              delivery_date=today + timedelta(days=9)),
                 PurchaseLine(po_num="90081", line=1, supplier_name="Mondi", item_num="GR00262", quantity=4000,
                              delivered=0, unit="KG", po_date=today - timedelta(days=5),
                              delivery_date=today + timedelta(days=20))]
        return [x for x in lines if x.item_num in item_nums]

    def open_purchase_orders(self, supplier_num: str) -> list[PurchaseOrder]:
        from datetime import date, timedelta

        today = date.today()
        orders = {
            "1001": [
                PurchaseOrder(po_num="4500231", po_date=today - timedelta(days=20), delivery_date=today + timedelta(days=5),
                              lines=[PurchaseOrderLine(line=1, item_num="DEMO-1001", description="PP bakje 500 ml transparant",
                                                       quantity=120000, delivered=0, unit="ST",
                                                       delivery_date=today + timedelta(days=5)),
                                     PurchaseOrderLine(line=2, item_num="DEMO-1002", description="PET folie 40 micron",
                                                       quantity=8000, delivered=2000, unit="M2",
                                                       delivery_date=today + timedelta(days=5))]),
                PurchaseOrder(po_num="4500244", po_date=today - timedelta(days=8), delivery_date=today + timedelta(days=12),
                              lines=[PurchaseOrderLine(line=1, item_num="DEMO-1001", description="PP bakje 500 ml transparant",
                                                       quantity=60000, delivered=0, unit="ST",
                                                       delivery_date=today + timedelta(days=12))]),
            ],
            "1002": [
                PurchaseOrder(po_num="4500250", po_date=today - timedelta(days=3), delivery_date=today + timedelta(days=7),
                              lines=[PurchaseOrderLine(line=1, item_num="DEMO-2001", description="Kartonnen doos 40x30x20",
                                                       quantity=5000, delivered=0, unit="ST",
                                                       delivery_date=today + timedelta(days=7))]),
            ],
        }
        return orders.get(supplier_num, [])

    def all_open_purchase_lines(self) -> list[OpenPoLine]:
        from datetime import date, timedelta

        t = date.today()
        d = lambda n: t + timedelta(days=n)  # noqa: E731
        rows = [
            ("4500231", 1, -20, "1001", "Silver Plastics GmbH", "AB-77120", "DEMO-1001", "PP bakje 500 ml transparant", 120000, 0, "ST", 3, 5),
            ("4500231", 2, -20, "1001", "Silver Plastics GmbH", "AB-77120", "DEMO-1002", "PET folie 40 micron", 8000, 2000, "M2", 3, 5),
            ("4500244", 1, -8, "1001", "Silver Plastics GmbH", "", "DEMO-1001", "PP bakje 500 ml transparant", 60000, 0, "ST", 12, None),
            ("4500250", 1, -3, "1002", "Karton NV", "OC-5521", "DEMO-2001", "Kartonnen doos 40x30x20", 5000, 0, "ST", 7, 7),
            ("90071", 1, -30, "1003", "Mondi", "MO-1182", "GR00262", "Kraftpapier 70 g/m²", 4000, 0, "KG", -12, -12),
            ("90080", 1, -12, "1004", "Pöls", "P-2207", "GR01962", "Papier wit 40 g/m²", 10000, 0, "KG", 4, 4),
            ("90081", 1, -5, "1005", "mosaico", "", "GR01772", "Papier gebleekt 35 g/m²", 52000, 0, "KG", 15, None),
            ("90084", 1, -2, "1004", "Pöls", "", "GR01963", "Papier wit 50 g/m²", 8000, 0, "KG", None, None),
        ]
        return [OpenPoLine(po_num=po, line=ln, po_date=d(pd), supplier_num=sn, supplier_name=name, supplier_ref=ref,
                           item_num=item, description=desc, ordered=q, delivered=dl, unit=u,
                           requested_date=None if rq is None else d(rq), confirmed_date=None if cf is None else d(cf))
                for po, ln, pd, sn, name, ref, item, desc, q, dl, u, rq, cf in rows]

    # Rapport leveranciers per artikel: elk jaar dezelfde aankopen en verkopen, per kwartaal gespreid.
    _DEMO_BUYS = {
        "1001": [("DEMO-1001", "PP bakje 500 ml transparant", "ST", 60000, 0.061, 0.075),
                 ("DEMO-1002", "PET folie 40 micron", "M2", 16000, 0.41, 0.52),
                 ("DEMO-1003", "PP deksel 500 ml", "ST", 20000, 0.032, 0.041)],
        "1002": [("DEMO-2001", "Kartonnen doos 40x30x20", "ST", 5000, 0.52, 0.69)],
    }
    _DEMO_TYPES = {"DEMO-1001": "P-ST", "DEMO-1002": "B-KL", "DEMO-1003": "STOP", "DEMO-2001": "B-ST"}

    @staticmethod
    def _quarters(date_from, date_to):
        from datetime import date

        for year in range(date_from.year, date_to.year + 1):
            for month in (2, 5, 8, 11):
                d = date(year, month, 15)
                if date_from <= d <= date_to:
                    yield d

    def supplier_purchases(self, supplier_num, date_from, date_to) -> list[PurchaseRecord]:
        out = []
        for d in self._quarters(date_from, date_to):
            grow = 1 + (d.year - 2025) * 0.2
            for item, desc, unit, qty, price, _ in self._DEMO_BUYS.get(supplier_num, []):
                q = round(qty / 4 * (grow if item != "DEMO-1003" else 1 / grow))
                out.append(PurchaseRecord(item_num=item, description=desc, po_date=d, quantity=q,
                                          amount=round(q * price * (1 + (d.year - 2025) * 0.04), 2), unit=unit))
        return out

    def item_sales(self, item_nums, date_from, date_to) -> list[SaleRecord]:
        from datetime import timedelta

        prices = {i: (p, s) for rows in self._DEMO_BUYS.values() for i, _, _, _, p, s in rows}
        qtys = {i: q for rows in self._DEMO_BUYS.values() for i, _, _, q, _, _ in rows}
        out = []
        for d in self._quarters(date_from, date_to):
            for item in item_nums:
                if item in prices and d + timedelta(days=20) <= date_to:
                    q = qtys[item] / 4 * 0.95
                    out.append(SaleRecord(item_num=item, inv_date=d + timedelta(days=20), quantity=q,
                                          amount=round(q * prices[item][1], 2), last_purchase_price=prices[item][0]))
        return out

    def item_types(self, item_nums) -> dict[str, str]:
        return {i: self._DEMO_TYPES.get(i, "") for i in item_nums}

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

    def purchase_order(self, po_num: str) -> PoDetail | None:
        po = _PO_DETAILS.get(po_num.strip())
        return po.model_copy(deep=True) if po else None

    def supplier_by_vat(self, vat: str) -> SupplierSummary | None:
        num = _SUPPLIER_VAT.get(normalize_vat(vat))
        return next((s for s in _SUPPLIERS if s.supplier_num == num), None)

    def ping(self) -> None:
        return None


_SUPPLIER_VAT = {"DE123456789": "1001", "BE0123456789": "1002"}
_PO_DETAILS = {
    "4500231": PoDetail(po_num="4500231", supplier_num="1001", supplier_name="Silver Plastics GmbH", status="40",
                        currency="EUR", total=10624.0, supplier_ref="AB-77120", receptions=[
        Reception(rcp_num="55120", delivery_note="LS-9001", status="90", lines=[
            ReceptionLine(po_line=1, item_num="DEMO-1001", description="PP bakje 500 ml transparant", received=120000,
                          unit="ST"),
            ReceptionLine(po_line=2, item_num="DEMO-1002", description="PET folie 40 micron", received=7800, unit="M2"),
        ]),
    ], lines=[
        PoLineDetail(line=1, item_num="DEMO-1001", description="PP bakje 500 ml transparant", supplier_item_num="SP-500",
                     ordered=120000, received=120000, unit="ST", price=0.0612),
        PoLineDetail(line=2, item_num="DEMO-1002", description="PET folie 40 micron", supplier_item_num="SP-F40",
                     ordered=8000, received=7800, unit="M2", price=0.41),
    ]),
    "4500250": PoDetail(po_num="4500250", supplier_num="1002", lines=[
        PoLineDetail(line=1, item_num="DEMO-2001", description="Kartonnen doos 40x30x20", ordered=5000, received=5000,
                     unit="ST", price=0.52),
    ]),
}
