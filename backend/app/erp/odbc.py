"""Progress OpenEdge via ODBC, alleen lezen.

Tabellen (databank odisy, schema PUB):
- ItemMst: artikel (ItemNum, DescTxt1, DescTxt2, Group1-4, StockUnit, ItemWeight, OrigCCtry)
- ItemEan: EAN/DUN-codes (ItemNum, EanDunCode)
- ItemGrpS: specificaties per artikel (ItemNum, SpcID, SpcValId, SpecVal)
- GrpSSpc: naam van een specificatie (SpcID -> SpecLabel/SpecName/DescId)
- GrpSSpVl: keuzewaarde van een specificatie (SpcValId -> SpecVal/DescId)
- adeq Descrip: teksten per taal (DescId, Language, DescTxt), aparte databank

Er zijn twee soorten specificatiegroepen (GrpStruc.GrpType): "E-SHOP" en "ACE".
De DoC-app mag alleen de E-SHOP-specificaties lezen (afspraak met Nico, 8/12/2026);
het filter staat in ERP_SPEC_GROUP_TYPE.

We lezen zonder record locks (READ UNCOMMITTED), anders faalt een opzoeking
wanneer iemand in het ERP net hetzelfde record bewerkt (fout -210015).

Prestaties: in dit ERP begint elke index met "RecCode", daarna "Company" en de
sleutel. Zonder voorwaarde op RecCode leest OpenEdge de hele tabel (seconden).
We sommen daarom alle RecCode-waarden van een tabel op (eenmaal per uur opgehaald)
en, voor adeq Descrip, ook alle Company-waarden. In ItemMst zijn rijen met een
niet-lege RecCode kapotte importrijen; daar filteren we op RecCode = ''.

ItemGrpS.SpecVal en GrpSSpVl.SpecVal zijn meestal leeg; de echte tekst staat in
adeq Descrip via DescId (taal N). Volgorde: tekst in odisy, anders Descrip.
De opzoektabellen GrpSSpc en GrpSSpVl filteren we niet op Company, omdat Company
niet in elke tabel dezelfde waarde heeft (bv. leeg in ItemMst, "ACE" elders).

Welke specificaties op de DoC komen, ligt nog niet vast; daarom geven we
voorlopig alle specificaties van het artikel terug.

Teksten halen we in het Nederlands, Frans en Engels op (Descrip.Language N/F/E),
omdat de DoC in die drie talen gemaakt wordt.

Verpakking: odisy ItemUnit bevat per artikel de eenheden met omrekening naar de
voorraadeenheid (ConvCount / ConvDenom) en gewichten. De DoC gebruikt de eenheid
VERP, met het aantal stuks (Nico, 8/12/2026; instelling ERP_PACKAGE_UNIT).
"""

import json
import logging
import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from ..schemas import (PurchaseRecord, SaleRecord, OpenPoLine, ArticleDetail, ArticleSpec, ArticleSummary, MachineLoad, OpenProductionOrder, OrderComponent, PoDetail, PoLineDetail, PurchaseOrder, Reception, ReceptionLine, PurchaseOrderLine,
                       Packaging, ProductionOrder, PurchaseLine, SupplierItem, SupplierSummary)
from .base import ErpError, normalize_vat
from .odbc_sales import SalesMixin

log = logging.getLogger("docapp.erp")

_MAXDATE = date.max

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _s(value) -> str:
    return "" if value is None else str(value).strip()


# Taalcode in Descrip -> taalcode in de app.
LANGUAGES = {"N": "nl", "F": "fr", "E": "en"}


def _float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _date(value):
    from datetime import date, datetime

    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class OdbcErp(SalesMixin):
    name = "odbc"

    def __init__(
        self,
        connection_string: str,
        company: str,
        schema: str = "PUB",
        adeq_connection_string: str = "",
        language: str = "N",
        spec_group_type: str = "E-SHOP",
        package_unit: str = "VERP",
        mnf_type: str = "TN",
        mnf_closed_status: str = "70",
        po_closed_statuses: str = "",
        po_lookback_days: int = 730,
        order_closed_statuses: str = "",
        quote_closed_statuses: str = "",
        cache_file: str = "",
    ) -> None:
        if not connection_string:
            raise ValueError("ERP_ODBC_CONNECTION is niet ingesteld")
        if not _IDENT.match(schema):
            raise ValueError(f"Ongeldige schemanaam: {schema!r}")
        self._conn_str = connection_string
        self._adeq_conn_str = adeq_connection_string
        self._company = company
        self._schema = schema
        self._language = language
        self._spec_group_type = spec_group_type
        self._package_unit = package_unit.strip().upper()
        self._mnf_type = mnf_type.strip()
        self._mnf_closed = mnf_closed_status.strip()
        self._po_closed_statuses = {x.strip() for x in po_closed_statuses.split(",") if x.strip()}
        self._po_lookback_days = po_lookback_days
        self._order_closed = {x.strip() for x in order_closed_statuses.split(",") if x.strip()}
        self._quote_closed = {x.strip() for x in quote_closed_statuses.split(",") if x.strip()}
        self._distinct_cache: dict[tuple[str, str, str], tuple[float, list[str]]] = {}
        self._distinct_locks: dict[tuple[str, str, str], threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._cache_file = cache_file
        self._load_cache_file()
        self._vat_cache: tuple[float, dict[str, SupplierSummary]] | None = None
        self._open_po_cache: tuple[float, list[OpenPoLine]] | None = None
        self._open_po_lock = threading.Lock()

    DISTINCT_TTL_SECONDS = 3600
    # (databank, tabel, kolom) die get_article nodig heeft; opgehaald bij het starten.
    _WARM_KEYS = [("odisy", "ItemEan", "RecCode"), ("odisy", "ItemGrpS", "RecCode"), ("odisy", "ItemUnit", "RecCode"),
                  ("odisy", "Supplier", "RecCode"), ("odisy", "Supplier", "Company"),
                  ("odisy", "SuppItem", "RecCode"), ("odisy", "SuppItem", "Company"),
                  ("odisy", "GrpMst", "RecCode"), ("odisy", "GrpMst", "Company"),
                  ("odisy", "PoMst", "RecCode"), ("odisy", "PoMst", "Company"),
                  ("odisy", "PoDtl", "RecCode"), ("odisy", "PoDtl", "Company"),
                  ("odisy", "PoRcpMst", "RecCode"), ("odisy", "PoRcpMst", "Company"),
                  ("odisy", "PoRcpDtl", "RecCode"), ("odisy", "PoRcpDtl", "Company"),
                  ("odisy", "MnfOrdM", "RecCode"), ("odisy", "MnfOrdM", "Company"),
                  ("odisy", "MnfCapD", "RecCode"), ("odisy", "MnfCapD", "Company"),
                  *[("odisy", t, c) for t in ("CustMst", "Address", "ContactP", "OrdMst", "OrdDtl", "OrdInvM",
                                               "OrdInvD", "OffMst", "OffDtl", "CustCond") for c in ("RecCode", "Company")],
                  ("adeq", "Descrip", "RecCode"), ("adeq", "Descrip", "Company")]

    def _fetch_distinct(self, cur, table: str, column: str) -> list[str]:
        cur.execute(f'SELECT DISTINCT "{column}" FROM {self._table(table)}')
        return sorted({"" if r[0] is None else str(r[0]) for r in cur.fetchall()})

    def _load_cache_file(self) -> None:
        """Waarden van de vorige keer: na een herstart is de app zo meteen snel.

        Ze krijgen tijdstip 0, dus refresh() vernieuwt ze op de achtergrond; tot dan blijven ze bruikbaar.
        """
        if not self._cache_file:
            return
        try:
            data = json.loads(Path(self._cache_file).read_text(encoding="utf-8"))
            for row in data.get("distinct", []):
                key = (str(row["db"]), str(row["table"]), str(row["column"]))
                self._distinct_cache[key] = (0.0, [str(v) for v in row["values"]])
        except FileNotFoundError:
            pass
        except Exception as exc:  # een kapot bestand mag het starten niet tegenhouden
            log.warning("ERP-cachebestand %s niet leesbaar: %s", self._cache_file, exc)

    def _save_cache_file(self) -> None:
        if not self._cache_file:
            return
        rows = [{"db": k[0], "table": k[1], "column": k[2], "values": v[1]} for k, v in sorted(self._distinct_cache.items())]
        path = Path(self._cache_file)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            tmp.write_text(json.dumps({"distinct": rows}), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            log.warning("ERP-cachebestand %s niet schrijfbaar: %s", self._cache_file, exc)
            tmp.unlink(missing_ok=True)

    def _lock_for(self, key: tuple[str, str, str]) -> threading.Lock:
        with self._locks_guard:
            return self._distinct_locks.setdefault(key, threading.Lock())

    def _distinct(self, cur, conn_key: str, table: str, column: str) -> list[str]:
        """Alle waarden van een (index)kolom, gecachet; nodig om de index te kunnen gebruiken.

        Een verlopen waarde blijft bruikbaar tot refresh() ze vernieuwt, zodat een gebruiker
        nooit op het ophalen moet wachten (behalve als de cache nog helemaal leeg is). Vragen
        meerdere schermen tegelijk dezelfde lege waarde, dan wachten ze op één en dezelfde opzoeking.
        """
        cache_key = (conn_key, table, column)
        hit = self._distinct_cache.get(cache_key)
        if hit:
            return hit[1]
        with self._lock_for(cache_key):
            hit = self._distinct_cache.get(cache_key)
            if hit:
                return hit[1]
            values = self._fetch_distinct(cur, table, column)
            self._distinct_cache[cache_key] = (time.monotonic(), values)
        self._save_cache_file()
        return values

    def refresh(self, force: bool = False) -> None:
        """Haal de RecCode/Company-waarden op of vernieuw ze (voor gebruik op de achtergrond)."""
        changed = False
        for conn_key, table, column in self._WARM_KEYS:
            if conn_key == "adeq" and not self._adeq_conn_str:
                continue
            key = (conn_key, table, column)
            hit = self._distinct_cache.get(key)
            if hit and not force and hit[0] and time.monotonic() - hit[0] < self.DISTINCT_TTL_SECONDS:
                continue
            with self._lock_for(key):
                hit = self._distinct_cache.get(key)
                if hit and not force and hit[0] and time.monotonic() - hit[0] < self.DISTINCT_TTL_SECONDS:
                    continue
                with self._cursor(self._adeq_conn_str if conn_key == "adeq" else None) as cur:
                    values = self._fetch_distinct(cur, table, column)
                self._distinct_cache[key] = (time.monotonic(), values)
                changed = True
        if changed:
            self._save_cache_file()

    def _in(self, column: str, values: list) -> tuple[str, list]:
        return f'"{column}" IN ({", ".join("?" for _ in values)})', list(values)

    def _table(self, name: str) -> str:
        return f'{self._schema}."{name}"'

    @contextmanager
    def _cursor(self, conn_str: str | None = None):
        try:
            import pyodbc
        except ImportError as exc:  # pragma: no cover - afhankelijk van de server
            raise ErpError("pyodbc of de ODBC-driver is niet geinstalleerd") from exc
        try:
            conn = pyodbc.connect(conn_str or self._conn_str, readonly=True, autocommit=False, timeout=10)
        except pyodbc.Error as exc:
            raise ErpError(f"Kan geen verbinding maken met het ERP: {exc}") from exc
        try:
            cur = conn.cursor()
            cur.execute("SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED")
            yield cur
        except pyodbc.Error as exc:
            raise ErpError(f"Fout bij het lezen uit het ERP: {exc}") from exc
        finally:
            try:
                conn.rollback()
            finally:
                conn.close()

    def _by_key(self, cur, table: str, key: str, columns: tuple[str, ...], ids, extra_where: str = "", extra_params=()) -> dict[int, tuple]:
        """Rijen per gehele sleutel; bij meerdere rijen wint de eerste met een niet-lege tekst."""
        keys = sorted({k for k in (_int(i) for i in ids) if k is not None})
        if not keys:
            return {}
        placeholders = ", ".join("?" for _ in keys)
        cols = ", ".join(f'"{c}"' for c in columns)
        cur.execute(
            f'SELECT "{key}", {cols} FROM {self._table(table)} WHERE "{key}" IN ({placeholders}){extra_where}',
            *keys,
            *extra_params,
        )
        found: dict[int, tuple] = {}
        for row in cur.fetchall():
            k = _int(row[0])
            if k is None:
                continue
            if k not in found or (not any(_s(x) for x in found[k][:-1]) and any(_s(x) for x in row[1:-1])):
                found[k] = tuple(row[1:])
        return found

    def _spec_definitions(self, cur, spc_ids) -> dict[int, tuple]:
        """Naam van elke specificatie, alleen uit groepen van het ingestelde type (bv. E-SHOP)."""
        keys = sorted({k for k in (_int(i) for i in spc_ids) if k is not None})
        if not keys:
            return {}
        placeholders = ", ".join("?" for _ in keys)
        sql = (
            f'SELECT s."SpcID", s."SpecLabel", s."SpecName", s."DescId" '
            f'FROM {self._table("GrpSSpc")} s, {self._table("GrpStruc")} g '
            f'WHERE s."GrpID" = g."GrpID" AND s."SpcID" IN ({placeholders})'
        )
        params: list = list(keys)
        if self._spec_group_type:
            sql += ' AND g."GrpType" = ?'
            params.append(self._spec_group_type)
        cur.execute(sql, *params)
        found: dict[int, tuple] = {}
        for row in cur.fetchall():
            k = _int(row[0])
            if k is not None and (k not in found or (not _s(found[k][0]) and not _s(found[k][1]))):
                found[k] = tuple(row[1:])
        return found

    def _descriptions(self, desc_ids) -> dict[int, dict[str, str]]:
        """Teksten uit adeq Descrip per DescId en per taal (leeg als adeq niet ingesteld is).

        Geeft {DescId: {"N": "...", "F": "...", "E": "..."}} terug, met enkel niet-lege teksten.
        """
        ids = sorted({k for k in (_int(i) for i in desc_ids) if k})
        if not self._adeq_conn_str or not ids:
            return {}
        languages = list(dict.fromkeys([self._language, *LANGUAGES]))
        with self._cursor(self._adeq_conn_str) as cur:
            rc_sql, rc = self._in("RecCode", self._distinct(cur, "adeq", "Descrip", "RecCode"))
            co_sql, co = self._in("Company", self._distinct(cur, "adeq", "Descrip", "Company"))
            lang_sql, langs = self._in("Language", languages)
            id_sql, id_params = self._in("DescId", ids)
            cur.execute(
                f'SELECT "DescId", "DescTxt", "Language" FROM {self._table("Descrip")} '
                f"WHERE {id_sql} AND {rc_sql} AND {co_sql} AND {lang_sql}",
                *id_params, *rc, *co, *langs,
            )
            found: dict[int, dict[str, str]] = {}
            for desc_id, text, lang in cur.fetchall():
                k, t, lang = _int(desc_id), _s(text), _s(lang)
                if k is not None and t and lang not in found.get(k, {}):
                    found.setdefault(k, {})[lang] = t
        return found

    def _packaging(self, cur, item_num: str) -> Packaging | None:
        rc_sql, rc = self._in("RecCode", self._distinct(cur, "odisy", "ItemUnit", "RecCode"))
        cur.execute(
            f'SELECT "UnitMeas", "ConvCount", "ConvDenom", "BrutWeight", "NetWeight" '
            f'FROM {self._table("ItemUnit")} WHERE {rc_sql} AND "Company" = ? AND "ItemNum" = ?',
            *rc,
            self._company,
            item_num,
        )
        for unit, count, denom, gross, net in cur.fetchall():
            if _s(unit).upper() != self._package_unit:
                continue
            count, denom = _float(count), _float(denom)
            quantity = count / denom if count is not None and denom else count
            return Packaging(unit=_s(unit), quantity=quantity, gross_weight=_float(gross), net_weight=_float(net))
        return None

    def ping(self) -> None:
        with self._cursor() as cur:
            cur.execute(f'SELECT TOP 1 "ItemNum" FROM {self._table("ItemMst")}')
            cur.fetchall()
        if self._adeq_conn_str:
            with self._cursor(self._adeq_conn_str) as cur:
                cur.execute(f'SELECT TOP 1 "DescId" FROM {self._table("Descrip")}')
                cur.fetchall()

    def _index_filter(self, cur, table: str, active_only: bool = False) -> tuple[str, list]:
        """RecCode en Company IN (alle waarden), zodat OpenEdge de index gebruikt.

        Leveranciersgegevens staan onder Company "ACE", artikels onder een lege Company;
        daarom filteren we hier niet op ERP_COMPANY.
        """
        codes = self._distinct(cur, "odisy", table, "RecCode")
        if active_only:  # RecCode D = verwijderd, I = beginwaarde
            codes = [c for c in codes if c.upper() not in ("D", "I")] or [""]
        rc_sql, rc = self._in("RecCode", codes)
        co_sql, co = self._in("Company", self._distinct(cur, "odisy", table, "Company"))
        return f"{rc_sql} AND {co_sql}", rc + co

    def search_suppliers(self, query: str, limit: int = 50) -> list[SupplierSummary]:
        limit = max(1, min(int(limit), 200))
        q = query.strip().upper()
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "Supplier")
            sql = f'SELECT TOP {limit} "SupplNum", "Name", "BlockOrd" FROM {self._table("Supplier")} WHERE {where}'
            if q.isdigit():
                sql += ' AND "SupplNum" = ?'
                params.append(int(q))
            elif q:
                sql += ' AND UPPER("Name") LIKE ?'
                params.append(f"%{q}%")
            cur.execute(sql + ' ORDER BY "Name"', *params)
            rows = cur.fetchall()
        seen, out = set(), []
        for num, name, blocked in rows:
            if _s(num) and _s(num) not in seen:
                seen.add(_s(num))
                out.append(SupplierSummary(supplier_num=_s(num), name=_s(name), blocked=bool(blocked)))
        return out

    def supplier_items(self, supplier_num: str) -> list[SupplierItem]:
        num = _int(supplier_num)
        if num is None:
            return []
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "SuppItem")
            cur.execute(
                f'SELECT "ItemNum", "SuppItmNum", "Desc1", "Group1", "Group2", "Group3", "Group4" '
                f'FROM {self._table("SuppItem")} WHERE {where} AND "SupplNum" = ?',
                *params, num,
            )
            rows = [r for r in cur.fetchall() if _s(r[0])]
            items: dict[str, SupplierItem] = {}
            for r in rows:
                items.setdefault(_s(r[0]), SupplierItem(
                    item_num=_s(r[0]), supplier_item_num=_s(r[1]), supplier_description=_s(r[2]),
                    groups=[_s(g) for g in r[3:7]],
                ))
            # Omschrijving van ACE; artikels die niet (meer) in ItemMst staan, vallen weg.
            nums = sorted(items)
            known: dict[str, tuple] = {}
            for start in range(0, len(nums), 200):
                chunk = nums[start:start + 200]
                in_sql, in_params = self._in("ItemNum", chunk)
                cur.execute(
                    f'SELECT "ItemNum", "DescTxt1", "Group1", "Group2", "Group3", "Group4", "DescId1" '
                    f'FROM {self._table("ItemMst")} '
                    f'WHERE "RecCode" = \'\' AND "Company" = ? AND {in_sql}',
                    self._company, *in_params,
                )
                known.update({_s(r[0]): r for r in cur.fetchall()})
        texts = self._descriptions([r[6] for r in known.values()])
        out = []
        for num_, item in sorted(items.items()):
            row = known.get(num_)
            if row is None:
                continue
            item.description = _s(row[1]) or texts.get(_int(row[6]), {}).get(self._language, "") or item.supplier_description
            if not any(item.groups):
                item.groups = [_s(g) for g in row[2:6]]
            out.append(item)
        return out

    def article_index(self) -> list[tuple[str, str]]:
        """Alle artikels met hun artikelgroep (Group1), voor het dashboard."""
        with self._cursor() as cur:
            cur.execute(
                f'SELECT "ItemNum", "Group1" FROM {self._table("ItemMst")} WHERE "RecCode" = \'\' AND "Company" = ?',
                self._company,
            )
            return [(_s(num), _s(group)) for num, group in cur.fetchall() if _s(num)]

    def group_names(self) -> dict[str, str]:
        """Naam per artikelgroep (GrpMst, enkel het eerste niveau)."""
        with self._cursor() as cur:
            rc_sql, rc = self._in("RecCode", self._distinct(cur, "odisy", "GrpMst", "RecCode"))
            co_sql, co = self._in("Company", self._distinct(cur, "odisy", "GrpMst", "Company"))
            cur.execute(
                f'SELECT "Group1", "Group2", "Group3", "Group4", "Groupdesc", "DescId" FROM {self._table("GrpMst")} '
                f"WHERE {rc_sql} AND {co_sql}",
                *rc, *co,
            )
            rows = [r for r in cur.fetchall() if _s(r[0]) and not any(_s(x) for x in r[1:4])]
        texts = self._descriptions([r[5] for r in rows])
        names: dict[str, str] = {}
        for r in rows:
            name = texts.get(_int(r[5]), {}).get(self._language) or _s(r[4])
            if name and not names.get(_s(r[0])):
                names[_s(r[0])] = name
        return names

    def describe_items(self, item_nums: list[str]) -> dict[str, str]:
        nums = sorted(set(item_nums))
        rows: list = []
        with self._cursor() as cur:
            for start in range(0, len(nums), 200):
                in_sql, in_params = self._in("ItemNum", nums[start:start + 200])
                cur.execute(
                    f'SELECT "ItemNum", "DescTxt1", "DescId1" FROM {self._table("ItemMst")} '
                    f'WHERE "RecCode" = \'\' AND "Company" = ? AND {in_sql}',
                    self._company, *in_params,
                )
                rows += cur.fetchall()
        texts = self._descriptions([r[2] for r in rows])
        return {_s(r[0]): _s(r[1]) or texts.get(_int(r[2]), {}).get(self._language, "") for r in rows}

    def production_orders(self, date_from, date_to) -> list[ProductionOrder]:
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "MnfOrdM")
            cur.execute(
                f'SELECT "MnfOrdNum", "ItemNum", "MnfStat", "MnfOrdDate", "MnfPlanDat", "MnfPlanWk", "PlanShift", '
                f'"MnfFinDate", "PlanQtyStck", "DlvQtyStck", "StockUnit", "OrdNum", "MnfGrpCde" '
                f'FROM {self._table("MnfOrdM")} WHERE {where} AND "MnfPlanDat" >= ? AND "MnfPlanDat" <= ?',
                *params, date_from, date_to,
            )
            rows = cur.fetchall()
        return [
            ProductionOrder(
                order_num=_s(r[0]), item_num=_s(r[1]), status=_s(r[2]), order_date=_date(r[3]), plan_date=_date(r[4]),
                plan_week=_int(r[5]), shift=_s(r[6]), finish_date=_date(r[7]), plan_qty=_float(r[8]),
                done_qty=_float(r[9]), unit=_s(r[10]), customer_order="" if not _int(r[11]) else _s(r[11]),
                group="" if r[12] is None else _s(r[12]),
            )
            for r in rows if _s(r[0])
        ]

    def _rows_in(self, cur, table: str, cols: str, key: str, values: list, extra: str = "", extra_params=(),
                 active_only: bool = False) -> list:
        """SELECT met de indexfilter en key IN (...) in stukken van 200."""
        where, params = self._index_filter(cur, table, active_only)
        rows: list = []
        values = sorted(set(values))
        for start in range(0, len(values), 200):
            in_sql, in_params = self._in(key, values[start:start + 200])
            cur.execute(f'SELECT {cols} FROM {self._table(table)} WHERE {where} AND {in_sql}{extra}',
                        *params, *in_params, *extra_params)
            rows += cur.fetchall()
        return rows

    def open_production_orders(self) -> list[OpenProductionOrder]:
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "MnfOrdM")
            sql = (f'SELECT "MnfOrdNum", "ItemNum", "MnfStat", "MnfOrdDate", "MnfPlanDat", "MnfPlanWk", "PlanShift", '
                   f'"MnfFinDate", "PlanQtyStck", "DlvQtyStck", "StockUnit", "OrdNum", "MnfGrpCde", "MnfType", "Ordline" '
                   f'FROM {self._table("MnfOrdM")} WHERE {where}')
            if self._mnf_closed:
                sql += ' AND "MnfStat" <> ?'
                params.append(self._mnf_closed)
            if self._mnf_type:
                sql += ' AND "MnfType" = ?'
                params.append(self._mnf_type)
            cur.execute(sql, *params)
            orders = [
                OpenProductionOrder(
                    order_num=_s(r[0]), item_num=_s(r[1]), status=_s(r[2]), order_date=_date(r[3]),
                    plan_date=_date(r[4]), plan_week=_int(r[5]), shift=_s(r[6]), finish_date=_date(r[7]),
                    plan_qty=_float(r[8]), done_qty=_float(r[9]), unit=_s(r[10]),
                    customer_order="" if not _int(r[11]) else _s(r[11]), group="" if r[12] is None else _s(r[12]),
                    mnf_type=_s(r[13]), order_line=_int(r[14]),
                )
                for r in cur.fetchall() if _s(r[0])
            ]
            if not orders:
                return []
            cust_orders = [int(o.customer_order) for o in orders if o.customer_order]
            heads = {_s(r[0]): (_s(r[1]), _date(r[2])) for r in
                     self._rows_in(cur, "OrdMst", '"OrdNum", "CustNum", "Orddate"', "OrdNum", cust_orders)}
            lines = {(_s(r[0]), _int(r[1])): (_date(r[2]) or _date(r[3]), _float(r[4])) for r in
                     self._rows_in(cur, "OrdDtl", '"OrdNum", "Ordline", "ConfDlvDat", "ReqDlvDat", "OrdQtyStck"',
                                   "OrdNum", cust_orders)}
            cust_nums = [int(c) for c, _ in heads.values() if c.isdigit()]
            names = {_s(r[0]): _s(r[1]) for r in self._rows_in(cur, "CustMst", '"CustNum", "Name"', "CustNum", cust_nums)}
            comps: dict[str, list[OrderComponent]] = {}
            for r in self._rows_in(cur, "MnfOrdC", '"MnfOrdNum", "ItemNum", "TotQtyStck", "StockUnit"', "MnfOrdNum",
                                   [int(o.order_num) for o in orders if o.order_num.isdigit()]):
                if _s(r[1]):
                    comps.setdefault(_s(r[0]), []).append(OrderComponent(item_num=_s(r[1]), quantity=_float(r[2]),
                                                                         unit=_s(r[3])))
        for o in orders:
            cust, received = heads.get(o.customer_order, ("", None))
            o.customer_num, o.received_date = cust, received
            o.customer_name = names.get(cust, "")
            o.delivery_date, o.delivery_qty = lines.get((o.customer_order, o.order_line), (None, None))
            o.components = comps.get(o.order_num, [])
        return orders

    def open_purchase_lines(self, item_nums: list[str]) -> list[PurchaseLine]:
        if not item_nums:
            return []
        with self._cursor() as cur:
            rows = self._rows_in(
                cur, "PoDtl", '"PoNum", "PoLine", "SupplNum", "ItemNum", "PoQtyStck", "DelvQtyStck", "StockUnit", '
                '"PoDate", "ConfDlvDat", "ReqDlvDat"', "ItemNum", item_nums)
            lines = [
                PurchaseLine(po_num=_s(r[0]), line=_int(r[1]), supplier_num=_s(r[2]), item_num=_s(r[3]),
                             quantity=_float(r[4]), delivered=_float(r[5]), unit=_s(r[6]), po_date=_date(r[7]),
                             delivery_date=_date(r[8]) or _date(r[9]))
                for r in rows if (_float(r[4]) or 0) > (_float(r[5]) or 0)
            ]
            if lines:
                names = {_s(r[0]): _s(r[1]) for r in self._rows_in(
                    cur, "PoMst", '"PoNum", "SupplName"', "PoNum", [int(x.po_num) for x in lines if x.po_num.isdigit()])}
                for x in lines:
                    x.supplier_name = names.get(x.po_num, "")
        return sorted(lines, key=lambda x: (x.item_num, x.delivery_date or x.po_date or _MAXDATE))

    def open_purchase_orders(self, supplier_num: str) -> list[PurchaseOrder]:
        """Via index PoMsti01 (RecCode, Company, SupplNum) de bestelbonnen van de leverancier,
        dan hun lijnen via PoDtli (PoNum); alleen lijnen die nog niet volledig geleverd zijn."""
        num = _int(supplier_num)
        if num is None:
            return []
        since = date.today() - timedelta(days=self._po_lookback_days)
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "PoMst", active_only=True)
            cur.execute(
                f'SELECT "PoNum", "PoDate", "PoStat" FROM {self._table("PoMst")} '
                f'WHERE {where} AND "SupplNum" = ? AND "PoDate" >= ?',
                *params, num, since,
            )
            heads = {_s(r[0]): _date(r[1]) for r in cur.fetchall()
                     if _s(r[0]) and _s(r[2]) not in self._po_closed_statuses}
            if not heads:
                return []
            rows = self._rows_in(
                cur, "PoDtl", '"PoNum", "PoLine", "ItemNum", "ItemDesc1", "PoQtyPur", "DelvQtyPur", "PurUnit", '
                '"ConfDlvDat", "ReqDlvDat", "FullDelv", "SupplNum"', "PoNum", [int(n) for n in heads if n.isdigit()],
                active_only=True)
        orders: dict[str, PurchaseOrder] = {}
        for r in rows:
            po, qty, done = _s(r[0]), _float(r[4]), _float(r[5])
            if po not in heads or bool(r[9]) or (qty is not None and (done or 0) >= qty) or _int(r[10]) != num:
                continue
            order = orders.setdefault(po, PurchaseOrder(po_num=po, po_date=heads[po]))
            line = PurchaseOrderLine(line=_int(r[1]), item_num=_s(r[2]), description=_s(r[3]), quantity=qty,
                                     delivered=done, unit=_s(r[6]), delivery_date=_date(r[7]) or _date(r[8]))
            order.lines.append(line)
        missing = sorted({x.item_num for o in orders.values() for x in o.lines if x.item_num and not x.description})
        if missing:
            texts = self.describe_items(missing)
            for o in orders.values():
                for x in o.lines:
                    x.description = x.description or texts.get(x.item_num, "")
        for o in orders.values():
            o.lines.sort(key=lambda x: x.line or 0)
            dates = [x.delivery_date for x in o.lines if x.delivery_date]
            o.delivery_date = min(dates) if dates else None
        return sorted(orders.values(), key=lambda o: (o.delivery_date or o.po_date or _MAXDATE, o.po_num))

    OPEN_PO_TTL_SECONDS = 120

    def all_open_purchase_lines(self) -> list[OpenPoLine]:
        """Bestelbonnen van de laatste ERP_PO_LOOKBACK_DAYS dagen die niet afgesloten zijn (PoStat), dan hun lijnen
        via PoDtli (PoNum); alleen lijnen die niet volledig geleverd zijn (FullDelv, geleverd < besteld).
        Twee minuten bewaard: het dashboard en de lijst vragen dezelfde gegevens."""
        with self._open_po_lock:
            now = time.time()
            if self._open_po_cache and now - self._open_po_cache[0] < self.OPEN_PO_TTL_SECONDS:
                return [x.model_copy() for x in self._open_po_cache[1]]
            lines = self._read_open_purchase_lines()
            self._open_po_cache = (now, lines)
            return [x.model_copy() for x in lines]

    def _read_open_purchase_lines(self) -> list[OpenPoLine]:
        since = date.today() - timedelta(days=self._po_lookback_days)
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "PoMst", active_only=True)
            cur.execute(
                f'SELECT "PoNum", "PoDate", "PoStat", "SupplNum", "SupplName", "SupConfNum" FROM {self._table("PoMst")} '
                f'WHERE {where} AND "PoDate" >= ?',
                *params, since,
            )
            heads = {_s(r[0]): r for r in cur.fetchall() if _s(r[0]) and _s(r[2]) not in self._po_closed_statuses}
            if not heads:
                return []
            rows = self._rows_in(
                cur, "PoDtl", '"PoNum", "PoLine", "ItemNum", "ItemDesc1", "PoQtyPur", "DelvQtyPur", "PurUnit", '
                '"ConfDlvDat", "ReqDlvDat", "FullDelv"', "PoNum", [int(n) for n in heads if n.isdigit()],
                active_only=True)
        lines: list[OpenPoLine] = []
        for r in rows:
            po, qty, done = _s(r[0]), _float(r[4]), _float(r[5])
            if po not in heads or bool(r[9]) or (qty is not None and (done or 0) >= qty):
                continue
            h = heads[po]
            lines.append(OpenPoLine(
                po_num=po, line=_int(r[1]), po_date=_date(h[1]), supplier_num=_s(h[3]), supplier_name=_s(h[4]),
                supplier_ref=_s(h[5]), item_num=_s(r[2]), description=_s(r[3]), ordered=qty, delivered=done,
                unit=_s(r[6]), confirmed_date=_date(r[7]), requested_date=_date(r[8])))
        missing = sorted({x.item_num for x in lines if x.item_num and not x.description})
        if missing:
            texts = self.describe_items(missing)
            for x in lines:
                x.description = x.description or texts.get(x.item_num, "")
        return lines

    def supplier_purchases(self, supplier_num: str, date_from: date, date_to: date) -> list[PurchaseRecord]:
        """Bestelbonnen van de leverancier via index PoMsti01 (RecCode, Company, SupplNum), dan hun lijnen via PoDtli.
        Aantal in voorraadeenheid (PoQtyStck) en waarde in euro (PoAmtDLc); geschrapte lijnen (RecCode D) niet."""
        num = _int(supplier_num)
        if num is None:
            return []
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "PoMst", active_only=True)
            cur.execute(
                f'SELECT "PoNum", "PoDate" FROM {self._table("PoMst")} '
                f'WHERE {where} AND "SupplNum" = ? AND "PoDate" >= ? AND "PoDate" <= ?',
                *params, num, date_from, date_to,
            )
            heads = {_s(r[0]): _date(r[1]) for r in cur.fetchall() if _s(r[0])}
            if not heads:
                return []
            rows = self._rows_in(
                cur, "PoDtl", '"PoNum", "ItemNum", "ItemDesc1", "PoQtyStck", "PoAmtDLc", "StockUnit", "SupplNum"',
                "PoNum", [int(n) for n in heads if n.isdigit()], active_only=True)
        out = [PurchaseRecord(item_num=_s(r[1]), description=_s(r[2]), po_date=heads.get(_s(r[0])),
                              quantity=_float(r[3]) or 0.0, amount=_float(r[4]) or 0.0, unit=_s(r[5]))
               for r in rows if _s(r[1]) and _s(r[0]) in heads and _int(r[6]) in (None, num)]
        missing = sorted({x.item_num for x in out if not x.description})
        if missing:
            texts = self.describe_items(missing)
            for x in out:
                x.description = x.description or texts.get(x.item_num, "")
        return out

    def item_sales(self, item_nums: list[str], date_from: date, date_to: date) -> list[SaleRecord]:
        """Verkooplijnen via de index op (RecCode, Company, ItemNum, …); creditnota's (InvCredCde C…) negatief."""
        if not item_nums:
            return []
        with self._cursor() as cur:
            rows = self._rows_in(
                cur, "OrdInvD", '"ItemNum", "InvDate", "QtyDelvSt", "OrdAmtDLc", "LastPurLc", "InvCredCde"', "ItemNum",
                item_nums, extra=' AND "InvDate" >= ? AND "InvDate" <= ?', extra_params=(date_from, date_to),
                active_only=True)
        out = []
        for item, day, qty, amount, last, code in rows:
            if not _s(item) or _date(day) is None:
                continue
            sign = -1 if _s(code).upper().startswith("C") else 1
            out.append(SaleRecord(item_num=_s(item), inv_date=_date(day), quantity=sign * abs(_float(qty) or 0.0),
                                  amount=sign * abs(_float(amount) or 0.0), last_purchase_price=_float(last)))
        return out

    def item_types(self, item_nums: list[str]) -> dict[str, str]:
        nums = sorted(set(item_nums))
        out: dict[str, str] = {}
        with self._cursor() as cur:
            for start in range(0, len(nums), 200):
                in_sql, in_params = self._in("ItemNum", nums[start:start + 200])
                cur.execute(
                    f'SELECT "ItemNum", "ItemStat3" FROM {self._table("ItemMst")} '
                    f'WHERE "RecCode" = \'\' AND "Company" = ? AND {in_sql}',
                    self._company, *in_params,
                )
                out.update({_s(r[0]): _s(r[1]).upper() for r in cur.fetchall()})
        return out

    def purchase_order(self, po_num: str) -> PoDetail | None:
        """PoMst + alle PoDtl-lijnen van één bestelbon, en de ontvangsten via PoRcpDtl (index PoNum, PoLine).

        Ontvangen per lijn = som van de ontvangen min teruggestuurde aantallen in de ontvangsten;
        zonder ontvangstlijnen het geleverde aantal op de bestellijn (DelvQtyPur)."""
        num = _int(po_num)
        if num is None:
            return None
        with self._cursor() as cur:
            heads = self._rows_in(cur, "PoMst", '"PoNum", "SupplNum", "PoDate", "SupplName", "PoStat", "Currency", '
                                  '"PoAmtMFc", "SupConfNum"', "PoNum", [num], active_only=True)
            if not heads:
                return None
            rows = self._rows_in(
                cur, "PoDtl", '"PoLine", "ItemNum", "ItemDesc1", "SupplCatlg", "PoQtyPur", "DelvQtyPur", "InvQtyPur", '
                '"PurUnit", "PurUntPric", "PriceUnit", "PoLinStat"', "PoNum", [num], active_only=True)
            rcp_rows = self._rows_in(
                cur, "PoRcpDtl", '"RcpNum", "PoLine", "ItemNum", "ItemDesc1", "RcvQtyPur", "RetQtyPur", "PurUnit"',
                "PoNum", [num], active_only=True)
            rcp_heads = {}
            if rcp_rows:
                rcp_heads = {_s(r[0]): r for r in self._rows_in(
                    cur, "PoRcpMst", '"RcpNum", "RcpDate", "DlvNoteNum", "RcpStat"', "RcpNum",
                    sorted({_int(r[0]) for r in rcp_rows if _int(r[0]) is not None}), active_only=True)}
        h = heads[0]
        po = PoDetail(po_num=str(num), supplier_num=_s(h[1]), po_date=_date(h[2]), supplier_name=_s(h[3]),
                      status=_s(h[4]), currency=_s(h[5]), total=_float(h[6]), supplier_ref=_s(h[7]))
        for r in rows:
            po.lines.append(PoLineDetail(line=_int(r[0]), item_num=_s(r[1]), description=_s(r[2]),
                                         supplier_item_num=_s(r[3]), ordered=_float(r[4]), received=_float(r[5]),
                                         invoiced=_float(r[6]), unit=_s(r[7]), price=_float(r[8]), price_unit=_s(r[9])))
        receptions: dict[str, Reception] = {}
        received: dict[int, float] = {}
        for r in rcp_rows:
            key = _s(r[0])
            head = rcp_heads.get(key)
            rec = receptions.setdefault(key, Reception(
                rcp_num=key, rcp_date=_date(head[1]) if head else None, delivery_note=_s(head[2]) if head else "",
                status=_s(head[3]) if head else ""))
            qty, ret = _float(r[4]), _float(r[5])
            rec.lines.append(ReceptionLine(po_line=_int(r[1]), item_num=_s(r[2]), description=_s(r[3]),
                                           received=qty, returned=ret, unit=_s(r[6])))
            if _int(r[1]) is not None:
                received[_int(r[1])] = received.get(_int(r[1]), 0.0) + (qty or 0) - (ret or 0)
        for x in po.lines:
            if x.line in received:
                x.received = received[x.line]
        missing = sorted({x.item_num for x in po.lines if x.item_num and not x.description})
        if missing:
            texts = self.describe_items(missing)
            for x in po.lines:
                x.description = x.description or texts.get(x.item_num, "")
        po.lines.sort(key=lambda x: x.line or 0)
        po.receptions = sorted(receptions.values(), key=lambda r: (r.rcp_date or _MAXDATE, r.rcp_num))
        for rec in po.receptions:
            rec.lines.sort(key=lambda x: x.po_line or 0)
        return po

    def supplier_by_vat(self, vat: str) -> SupplierSummary | None:
        key = normalize_vat(vat)
        if not key:
            return None
        now = time.time()
        if self._vat_cache is None or now - self._vat_cache[0] > self.DISTINCT_TTL_SECONDS:
            with self._cursor() as cur:
                where, params = self._index_filter(cur, "Supplier", active_only=True)
                cur.execute(f'SELECT "SupplNum", "Name", "VatNum", "BlockOrd" FROM {self._table("Supplier")} '
                            f'WHERE {where}', *params)
                rows = cur.fetchall()
            by_vat: dict[str, SupplierSummary] = {}
            for num, name, vat_num, blocked in rows:
                v = normalize_vat(_s(vat_num))
                if v and _s(num) and v not in by_vat:
                    by_vat[v] = SupplierSummary(supplier_num=_s(num), name=_s(name), blocked=bool(blocked))
            self._vat_cache = (now, by_vat)
        return self._vat_cache[1].get(key)

    def machine_load(self, date_from, date_to) -> list[MachineLoad]:
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "MnfCapD")
            cur.execute(
                f'SELECT "PlanDate", "Machine", "TimeAvlb", "TimeAdmit" FROM {self._table("MnfCapD")} '
                f'WHERE {where} AND "PlanDate" >= ? AND "PlanDate" <= ?',
                *params, date_from, date_to,
            )
            rows = cur.fetchall()
        load: dict[tuple, MachineLoad] = {}
        for day, machine, avail, admit in rows:
            d = _date(day)
            if d is None or not _s(machine):
                continue
            m = load.setdefault((d, _s(machine)), MachineLoad(day=d, machine=_s(machine)))
            m.available = max(m.available, _float(avail) or 0)
            m.planned += _float(admit) or 0
        return sorted(load.values(), key=lambda m: (m.day, m.machine))

    def search_articles(self, query: str, limit: int = 50) -> list[ArticleSummary]:
        """Artikels waarvan de code met de zoekterm begint eerst, daarna de rest."""
        limit = max(1, min(int(limit), 200))
        q = query.strip().upper()
        cols = '"ItemNum", "DescTxt1", "DescTxt2", "Group1", "Group2", "Group3", "Group4"'
        base = f'FROM {self._table("ItemMst")} WHERE "RecCode" = \'\' AND "Company" = ? '
        with self._cursor() as cur:
            cur.execute(
                f'SELECT TOP {limit} {cols} {base}AND UPPER("ItemNum") LIKE ? ORDER BY "ItemNum"',
                self._company,
                f"{q}%",
            )
            rows = list(cur.fetchall())
            if len(rows) < limit:
                cur.execute(
                    f'SELECT TOP {limit} {cols} {base}'
                    f'AND (UPPER("ItemNum") LIKE ? OR UPPER("DescTxt1") LIKE ?) ORDER BY "ItemNum"',
                    self._company,
                    f"%{q}%",
                    f"%{q}%",
                )
                seen = {_s(r[0]) for r in rows}
                rows += [r for r in cur.fetchall() if _s(r[0]) not in seen]
        return [
            ArticleSummary(
                item_num=_s(r[0]),
                description=_s(r[1]),
                description2=_s(r[2]),
                groups=[_s(g) for g in r[3:7]],
            )
            for r in rows[:limit]
        ]

    def get_article(self, item_num: str) -> ArticleDetail | None:
        with self._cursor() as cur:
            cur.execute(
                f'SELECT "ItemNum", "DescTxt1", "DescTxt2", "Group1", "Group2", "Group3", "Group4", '
                f'"StockUnit", "ItemWeight", "OrigCCtry", "DescId1", "DescId2" '
                f'FROM {self._table("ItemMst")} WHERE "RecCode" = \'\' AND "Company" = ? AND "ItemNum" = ?',
                self._company,
                item_num,
            )
            row = cur.fetchone()
            if row is None:
                return None
            rc_sql, rc = self._in("RecCode", self._distinct(cur, "odisy", "ItemEan", "RecCode"))
            cur.execute(
                f'SELECT "EanDunCode" FROM {self._table("ItemEan")} '
                f'WHERE {rc_sql} AND "Company" = ? AND "ItemNum" = ?',
                *rc,
                self._company,
                item_num,
            )
            eans = [_s(r[0]) for r in cur.fetchall() if _s(r[0])]
            rc_sql, rc = self._in("RecCode", self._distinct(cur, "odisy", "ItemGrpS", "RecCode"))
            cur.execute(
                f'SELECT "SpcID", "SpcValId", "SpecVal" FROM {self._table("ItemGrpS")} '
                f'WHERE {rc_sql} AND "Company" = ? AND "ItemNum" = ?',
                *rc,
                self._company,
                item_num,
            )
            spec_rows = cur.fetchall()
            # Opzoektabellen niet op Company filteren (zie bovenaan).
            spec_defs = self._spec_definitions(cur, [r[0] for r in spec_rows])
            spec_rows = [r for r in spec_rows if _int(r[0]) in spec_defs]
            spec_vals = self._by_key(cur, "GrpSSpVl", "SpcValId", ("SpecVal", "DescId"), [r[1] for r in spec_rows])
            packaging = self._packaging(cur, item_num)

        item_desc_ids = [row[10], row[11]]
        texts = self._descriptions(
            item_desc_ids + [d[-1] for d in spec_defs.values()] + [v[-1] for v in spec_vals.values()]
        )

        def per_language(desc_id, fallback: str = "") -> dict[str, str]:
            """Tekst per app-taal; een vaste tekst uit odisy geldt voor elke taal zonder vertaling."""
            found = texts.get(_int(desc_id), {})
            result = {app: found.get(erp, "") for erp, app in LANGUAGES.items()}
            return {app: text or fallback for app, text in result.items() if text or fallback}

        def default(texts_by_lang: dict[str, str]) -> str:
            return texts_by_lang.get(LANGUAGES.get(self._language, "nl"), "")

        def names_of(spc_id) -> dict[str, str]:
            d = spec_defs.get(_int(spc_id))
            if not d:
                return {}
            return per_language(d[2], _s(d[0]) or _s(d[1]))

        def values_of(r) -> dict[str, str]:
            v = spec_vals.get(_int(r[1]))
            found = per_language(v[1], _s(v[0])) if v else {}
            return found or per_language(None, _s(r[2]))

        specs = []
        for r in spec_rows:
            names, values = names_of(r[0]), values_of(r)
            specs.append(ArticleSpec(spec_id=_s(r[0]), name=default(names), value=default(values), names=names, values=values))
        descriptions = per_language(row[10], _s(row[1]))
        descriptions2 = per_language(row[11], _s(row[2]))
        return ArticleDetail(
            item_num=_s(row[0]),
            description=_s(row[1]) or default(descriptions),
            description2=_s(row[2]) or default(descriptions2),
            groups=[_s(g) for g in row[3:7]],
            descriptions=descriptions,
            descriptions2=descriptions2,
            packaging=packaging,
            stock_unit=_s(row[7]),
            weight=float(row[8]) if row[8] is not None else None,
            origin_country=_s(row[9]),
            ean_codes=eans,
            specifications=specs,
        )
