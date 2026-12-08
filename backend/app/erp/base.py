from typing import Protocol

from ..schemas import ArticleDetail, ArticleSummary, SupplierItem, SupplierSummary


class ErpError(Exception):
    """Het ERP is niet bereikbaar of gaf een fout."""


class ErpSource(Protocol):
    name: str

    def search_articles(self, query: str, limit: int = 50) -> list[ArticleSummary]: ...

    def get_article(self, item_num: str) -> ArticleDetail | None: ...

    def search_suppliers(self, query: str, limit: int = 50) -> list[SupplierSummary]: ...

    def supplier_items(self, supplier_num: str) -> list[SupplierItem]: ...

    def ping(self) -> None:
        """Gooit ErpError als het ERP niet bereikbaar is."""
        ...
