from typing import Protocol

from ..schemas import ArticleDetail, ArticleSummary


class ErpError(Exception):
    """Het ERP is niet bereikbaar of gaf een fout."""


class ErpSource(Protocol):
    name: str

    def search_articles(self, query: str, limit: int = 50) -> list[ArticleSummary]: ...

    def get_article(self, item_num: str) -> ArticleDetail | None: ...

    def ping(self) -> None:
        """Gooit ErpError als het ERP niet bereikbaar is."""
        ...
