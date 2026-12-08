"""Progress OpenEdge via ODBC, alleen lezen.

Tabellen (databank odisy, schema PUB):
- ItemMst: artikel (ItemNum, DescTxt1, DescTxt2, Group1-4, StockUnit, ItemWeight, OrigCCtry)
- ItemEan: EAN/DUN-codes (ItemNum, EanDunCode)
- ItemGrpS: specificaties per artikel (ItemNum, SpcID, SpecVal)

Welke specificatiecodes op de DoC komen, ligt nog niet vast; daarom geven we
voorlopig alle specificaties van het artikel terug.
"""

import re
from contextlib import contextmanager

from ..schemas import ArticleDetail, ArticleSpec, ArticleSummary
from .base import ErpError

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _s(value) -> str:
    return "" if value is None else str(value).strip()


class OdbcErp:
    name = "odbc"

    def __init__(self, connection_string: str, company: str, schema: str = "PUB") -> None:
        if not connection_string:
            raise ValueError("ERP_ODBC_CONNECTION is niet ingesteld")
        if not _IDENT.match(schema):
            raise ValueError(f"Ongeldige schemanaam: {schema!r}")
        self._conn_str = connection_string
        self._company = company
        self._schema = schema

    def _table(self, name: str) -> str:
        return f'{self._schema}."{name}"'

    @contextmanager
    def _cursor(self):
        try:
            import pyodbc
        except ImportError as exc:  # pragma: no cover - afhankelijk van de server
            raise ErpError("pyodbc of de ODBC-driver is niet geinstalleerd") from exc
        try:
            conn = pyodbc.connect(self._conn_str, readonly=True, autocommit=True, timeout=10)
        except pyodbc.Error as exc:
            raise ErpError(f"Kan geen verbinding maken met het ERP: {exc}") from exc
        try:
            yield conn.cursor()
        except pyodbc.Error as exc:
            raise ErpError(f"Fout bij het lezen uit het ERP: {exc}") from exc
        finally:
            conn.close()

    def ping(self) -> None:
        with self._cursor() as cur:
            cur.execute(f'SELECT TOP 1 "ItemNum" FROM {self._table("ItemMst")}')
            cur.fetchall()

    def search_articles(self, query: str, limit: int = 50) -> list[ArticleSummary]:
        limit = max(1, min(int(limit), 200))
        like = f"%{query.strip().upper()}%"
        sql = (
            f'SELECT TOP {limit} "ItemNum", "DescTxt1", "DescTxt2", '
            f'"Group1", "Group2", "Group3", "Group4" '
            f'FROM {self._table("ItemMst")} '
            f'WHERE "Company" = ? AND (UPPER("ItemNum") LIKE ? OR UPPER("DescTxt1") LIKE ?) '
            f'ORDER BY "ItemNum"'
        )
        with self._cursor() as cur:
            cur.execute(sql, self._company, like, like)
            rows = cur.fetchall()
        return [
            ArticleSummary(
                item_num=_s(r[0]),
                description=_s(r[1]),
                description2=_s(r[2]),
                groups=[_s(g) for g in r[3:7]],
            )
            for r in rows
        ]

    def get_article(self, item_num: str) -> ArticleDetail | None:
        with self._cursor() as cur:
            cur.execute(
                f'SELECT "ItemNum", "DescTxt1", "DescTxt2", "Group1", "Group2", "Group3", "Group4", '
                f'"StockUnit", "ItemWeight", "OrigCCtry" '
                f'FROM {self._table("ItemMst")} WHERE "Company" = ? AND "ItemNum" = ?',
                self._company,
                item_num,
            )
            row = cur.fetchone()
            if row is None:
                return None
            cur.execute(
                f'SELECT "EanDunCode" FROM {self._table("ItemEan")} '
                f'WHERE "Company" = ? AND "ItemNum" = ?',
                self._company,
                item_num,
            )
            eans = [_s(r[0]) for r in cur.fetchall() if _s(r[0])]
            cur.execute(
                f'SELECT "SpcID", "SpecVal" FROM {self._table("ItemGrpS")} '
                f'WHERE "Company" = ? AND "ItemNum" = ?',
                self._company,
                item_num,
            )
            specs = [ArticleSpec(spec_id=_s(r[0]), value=_s(r[1])) for r in cur.fetchall()]
        return ArticleDetail(
            item_num=_s(row[0]),
            description=_s(row[1]),
            description2=_s(row[2]),
            groups=[_s(g) for g in row[3:7]],
            stock_unit=_s(row[7]),
            weight=float(row[8]) if row[8] is not None else None,
            origin_country=_s(row[9]),
            ean_codes=eans,
            specifications=specs,
        )
