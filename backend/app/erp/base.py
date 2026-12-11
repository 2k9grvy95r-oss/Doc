from typing import Protocol

from datetime import date

from ..schemas import OpenProductionOrder, PurchaseLine, ArticleDetail, ArticleSummary, MachineLoad, PoDetail, ProductionOrder, PurchaseOrder, SupplierItem, SupplierSummary


def normalize_vat(vat: str) -> str:
    """BE 0123.456.789 -> BE0123456789; zonder landcode wordt BE verondersteld."""
    v = "".join(ch for ch in (vat or "").upper() if ch.isalnum())
    if v.isdigit():
        v = "BE" + v
    if v.startswith("BE") and len(v) == 11:  # oud nummer met 9 cijfers
        v = "BE0" + v[2:]
    return v


class ErpError(Exception):
    """Het ERP is niet bereikbaar of gaf een fout."""


class ErpSource(Protocol):
    name: str

    def search_articles(self, query: str, limit: int = 50) -> list[ArticleSummary]: ...

    def get_article(self, item_num: str) -> ArticleDetail | None: ...

    def search_suppliers(self, query: str, limit: int = 50) -> list[SupplierSummary]: ...

    def supplier_items(self, supplier_num: str) -> list[SupplierItem]: ...

    def article_index(self) -> list[tuple[str, str]]:
        """(artikelnummer, Group1) van alle artikels."""
        ...

    def group_names(self) -> dict[str, str]: ...

    def describe_items(self, item_nums: list[str]) -> dict[str, str]: ...

    def production_orders(self, date_from: date, date_to: date) -> list[ProductionOrder]:
        """Productieorders met een plandatum in deze periode."""
        ...

    def open_production_orders(self) -> list[OpenProductionOrder]:
        """Alle productieorders die nog niet afgesloten zijn, met klantorder en grondstoffen."""
        ...

    def open_purchase_lines(self, item_nums: list[str]) -> list[PurchaseLine]:
        """Aankooporderlijnen voor deze artikels die nog niet volledig geleverd zijn."""
        ...

    def open_purchase_orders(self, supplier_num: str) -> list[PurchaseOrder]:
        """Bestelbonnen aan deze leverancier met lijnen die nog niet volledig geleverd zijn."""
        ...

    def purchase_order(self, po_num: str) -> PoDetail | None:
        """Een bestelbon met al zijn lijnen (besteld, ontvangen, prijs), ook als hij volledig geleverd is."""
        ...

    def supplier_by_vat(self, vat: str) -> SupplierSummary | None:
        """De leverancier met dit btw-nummer (Supplier.VatNum), voor facturen uit de mailbox."""
        ...

    def machine_load(self, date_from: date, date_to: date) -> list[MachineLoad]: ...

    def ping(self) -> None:
        """Gooit ErpError als het ERP niet bereikbaar is."""
        ...
