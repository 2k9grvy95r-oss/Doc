from typing import Protocol

from datetime import date

from ..schemas import ArticleDetail, ArticleSummary, MachineLoad, ProductionOrder, SupplierItem, SupplierSummary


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

    def machine_load(self, date_from: date, date_to: date) -> list[MachineLoad]: ...

    def ping(self) -> None:
        """Gooit ErpError als het ERP niet bereikbaar is."""
        ...
