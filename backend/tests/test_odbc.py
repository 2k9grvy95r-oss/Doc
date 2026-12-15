"""Test de ODBC-bron met een nagebootste pyodbc, zonder echte Progress-databank."""

import sys
import types

import pytest

from app.erp.base import ErpError
from app.erp.odbc import OdbcErp


class FakeCursor:
    def __init__(self, results, log):
        self._results = results
        self._log = log
        self._rows = []

    def execute(self, sql, *params):
        self._log.append((sql, params))
        if "SELECT DISTINCT" in sql and not any("DISTINCT" in k for k in self._results):
            self._rows = [("",), ("C",)]
            return
        for key, rows in self._results.items():
            if key in sql:
                self._rows = list(rows)
                return
        self._rows = []

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


@pytest.fixture
def fake_pyodbc(monkeypatch):
    log, results, connect_kwargs = [], {}, {}

    class Error(Exception):
        pass

    class Conn:
        def cursor(self):
            return FakeCursor(results, log)

        def rollback(self):
            log.append(("ROLLBACK", ()))

        def close(self):
            pass

    def connect(conn_str, **kwargs):
        connect_kwargs.update(kwargs)
        if "FAIL" in conn_str:
            raise Error("geen verbinding")
        return Conn()

    module = types.SimpleNamespace(connect=connect, Error=Error)
    monkeypatch.setitem(sys.modules, "pyodbc", module)
    return types.SimpleNamespace(log=log, results=results, kwargs=connect_kwargs)


def test_connects_read_only_without_locks(fake_pyodbc):
    OdbcErp("DSN=x", company="001").ping()
    assert fake_pyodbc.kwargs["readonly"] is True
    assert fake_pyodbc.log[0][0] == "SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED"
    assert fake_pyodbc.log[-1][0] == "ROLLBACK"


def test_search_filters_on_company_and_uses_parameters(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1  ", "Bakje ", None, "VERP", "PP", "", "")]
    erp = OdbcErp("DSN=x", company="001")
    hits = erp.search_articles("bak'; DROP", limit=10)
    assert [h.item_num for h in hits] == ["A1"]  # geen dubbels uit de twee zoekrondes
    assert hits[0].description2 == ""
    prefix_sql, prefix_params = [(q, p) for q, p in fake_pyodbc.log if 'PUB."ItemMst"' in q][0]
    assert prefix_params == ("001", "BAK'; DROP%")
    sql, params = [(q, p) for q, p in fake_pyodbc.log if 'PUB."ItemMst"' in q][1]
    assert "TOP 10" in sql and "DROP" not in sql
    assert params == ("001", "%BAK'; DROP%", "%BAK'; DROP%")
    assert "\"RecCode\" = ''" in sql


def test_detail_reads_ean_and_specs(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1", "Bakje", "", "VERP", "", "", "", "ST", 0.5, "BE", 77, 0)]
    fake_pyodbc.results['FROM PUB."ItemEan"'] = [("5400000000017",), ("",)]
    fake_pyodbc.results['FROM PUB."ItemGrpS"'] = [(12, 340, ""), (13, None, "70 g/m2"), (14, 341, "")]
    fake_pyodbc.results['FROM PUB."GrpSSpc" s'] = [
        (12, "", "Voedselgeschiktheid", 0),
        (13, "Dikte", "", 0),
        (14, "", "", 900),
    ]
    fake_pyodbc.results['FROM PUB."GrpSSpVl"'] = [(340, "", 580492), (341, "Blauw", 0)]
    fake_pyodbc.results['FROM PUB."Descrip"'] = [
        (580492, "Niet voedingsgeschikt", "N"),
        (580492, "Not suitable for food", "E"),
        (900, "Kleur", "N"),
        (900, "Couleur", "F"),
        (77, "Bakje NL", "N"),
        (77, "Barquette", "F"),
    ]
    fake_pyodbc.results['FROM PUB."ItemUnit"'] = [("ST", 1, 1, 0.01, 0.01), ("DOOS", 50, 1, 1, 1), ("VERP", 1000, 2, 6.5, 6.0)]
    erp = OdbcErp("DSN=x", company="001", adeq_connection_string="DSN=adeq")
    art = erp.get_article("A1")
    assert art.ean_codes == ["5400000000017"]
    assert [(s.spec_id, s.name, s.value) for s in art.specifications] == [
        ("12", "Voedselgeschiktheid", "Niet voedingsgeschikt"),
        ("13", "Dikte", "70 g/m2"),
        ("14", "Kleur", "Blauw"),
    ]
    lookup_sql, lookup_params = next((q, p) for q, p in fake_pyodbc.log if 'PUB."GrpSSpc"' in q)
    assert '"Company"' not in lookup_sql and lookup_params == (12, 13, 14, "E-SHOP")
    assert 'g."GrpType" = ?' in lookup_sql
    desc_sql, desc_params = next((q, p) for q, p in fake_pyodbc.log if 'PUB."Descrip"' in q and "DISTINCT" not in q)
    assert '"Language" IN (?, ?, ?)' in desc_sql
    assert desc_params == (77, 900, 580492, "", "C", "", "C", "N", "F", "E")
    assert art.specifications[0].values == {"nl": "Niet voedingsgeschikt", "en": "Not suitable for food"}
    assert art.specifications[2].names == {"nl": "Kleur", "fr": "Couleur"}
    assert art.specifications[1].names == {"nl": "Dikte", "fr": "Dikte", "en": "Dikte"}
    assert art.description == "Bakje" and art.descriptions == {"nl": "Bakje NL", "fr": "Barquette", "en": "Bakje"}
    assert art.packaging.unit == "VERP" and art.packaging.quantity == 500 and art.packaging.gross_weight == 6.5
    grps_sql, grps_params = next((q, p) for q, p in fake_pyodbc.log if 'FROM PUB."ItemGrpS"' in q and "DISTINCT" not in q)
    assert '"RecCode" IN (?, ?)' in grps_sql and grps_params == ("", "C", "001", "A1")
    assert art.weight == 0.5


def test_without_adeq_values_stay_empty(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1", "Bakje", "", "", "", "", "", "ST", None, "", 0, 0)]
    fake_pyodbc.results['FROM PUB."ItemGrpS"'] = [(12, 340, "")]
    fake_pyodbc.results['FROM PUB."GrpSSpc" s'] = [(12, "Voedselgeschiktheid", "", 0)]
    fake_pyodbc.results['FROM PUB."GrpSSpVl"'] = [(340, "", 580492)]
    art = OdbcErp("DSN=x", company="001").get_article("A1")
    assert art.specifications[0].value == ""
    assert not any('"Descrip"' in q for q, _ in fake_pyodbc.log)


def test_detail_missing(fake_pyodbc):
    assert OdbcErp("DSN=x", company="001").get_article("X") is None


def test_connection_error_becomes_erp_error(fake_pyodbc):
    with pytest.raises(ErpError):
        OdbcErp("DSN=FAIL", company="001").ping()


def test_rejects_bad_schema():
    with pytest.raises(ValueError):
        OdbcErp("DSN=x", company="001", schema='PUB"; --')


def test_only_specs_of_configured_group_type(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1", "Bakje", "", "", "", "", "", "ST", None, "", 0, 0)]
    fake_pyodbc.results['FROM PUB."ItemGrpS"'] = [(430, None, "x"), (1001, None, "Niet-geweven")]
    # De database geeft voor het E-SHOP-filter enkel spec 1001 terug.
    fake_pyodbc.results['FROM PUB."GrpSSpc" s'] = [(1001, "Materiaal", "", 0)]
    art = OdbcErp("DSN=x", company="").get_article("A1")
    assert [(s.spec_id, s.name, s.value) for s in art.specifications] == [("1001", "Materiaal", "Niet-geweven")]


def test_distinct_values_are_cached(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1", "Bakje", "", "", "", "", "", "ST", None, "", 0, 0)]
    erp = OdbcErp("DSN=x", company="")
    erp.get_article("A1")
    erp.get_article("A1")
    distinct = [q for q, _ in fake_pyodbc.log if "SELECT DISTINCT" in q]
    assert len(distinct) == 3  # ItemEan, ItemGrpS en ItemUnit, elk maar een keer


def test_refresh_warms_cache_so_requests_do_not_wait(fake_pyodbc):
    erp = OdbcErp("DSN=x", company="", adeq_connection_string="DSN=adeq")
    erp.refresh()
    assert len([q for q, _ in fake_pyodbc.log if "SELECT DISTINCT" in q]) == len(OdbcErp._WARM_KEYS)
    fake_pyodbc.log.clear()
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1", "Bakje", "", "", "", "", "", "ST", None, "", 0, 0)]
    erp.get_article("A1")
    erp.refresh()  # nog niet verlopen: niets opnieuw ophalen
    assert not any("SELECT DISTINCT" in q for q, _ in fake_pyodbc.log)



def test_cache_file_makes_restart_fast(fake_pyodbc, tmp_path):
    cache = tmp_path / "erp-cache.json"
    erp = OdbcErp("DSN=x", company="", adeq_connection_string="DSN=adeq", cache_file=str(cache))
    erp.refresh()
    assert cache.exists()
    fake_pyodbc.log.clear()
    # Na een herstart: de waarden komen uit het bestand, een scherm hoeft niet op DISTINCT te wachten.
    restarted = OdbcErp("DSN=x", company="", adeq_connection_string="DSN=adeq", cache_file=str(cache))
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1", "Bakje", "", "", "", "", "", "ST", None, "", 0, 0)]
    restarted.get_article("A1")
    assert not any("SELECT DISTINCT" in q for q, _ in fake_pyodbc.log)
    # Maar de achtergrondvernieuwing haalt ze wel opnieuw op.
    restarted.refresh()
    assert len([q for q, _ in fake_pyodbc.log if "SELECT DISTINCT" in q]) == len(OdbcErp._WARM_KEYS)


def test_broken_cache_file_is_ignored(fake_pyodbc, tmp_path):
    cache = tmp_path / "erp-cache.json"
    cache.write_text("kapot", encoding="utf-8")
    erp = OdbcErp("DSN=x", company="", cache_file=str(cache))
    erp.refresh()
    assert "distinct" in cache.read_text(encoding="utf-8")

def test_suppliers_and_their_items(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."Supplier"'] = [(1001, "Silver Plastics GmbH ", 0), (1001, "dubbel", 0)]
    fake_pyodbc.results['FROM PUB."SuppItem"'] = [
        ("HY00002", "SP-1", "PP tray", "VERP", "", "", ""),
        ("WEG", "SP-2", "bestaat niet meer", "", "", "", ""),
        ("", "SP-3", "zonder artikel", "", "", "", ""),
    ]
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("HY00002", "", "VERP", "PP", "", "", 580)]
    fake_pyodbc.results['FROM PUB."Descrip"'] = [(580, "PP schaal", "N")]
    erp = OdbcErp("DSN=x", company="", adeq_connection_string="DSN=adeq")
    hits = erp.search_suppliers("silver")
    assert [(h.supplier_num, h.name) for h in hits] == [("1001", "Silver Plastics GmbH")]
    sql, params = next((q, p) for q, p in fake_pyodbc.log if 'FROM PUB."Supplier"' in q and "DISTINCT" not in q)
    assert '"Company" IN' in sql and params[-1] == "%SILVER%"
    items = erp.supplier_items("1001")
    assert [(i.item_num, i.description, i.supplier_item_num) for i in items] == [("HY00002", "PP schaal", "SP-1")]
    sql, params = next((q, p) for q, p in fake_pyodbc.log if 'FROM PUB."SuppItem"' in q and "DISTINCT" not in q)
    assert params[-1] == 1001
    assert erp.supplier_items("abc") == []


def test_article_index_and_group_names(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1", "SCHAL"), ("A2", ""), ("", "X")]
    fake_pyodbc.results['FROM PUB."GrpMst"'] = [
        ("SCHAL", "", "", "", "Schalen", 0),
        ("SCHAL", "PP", "", "", "Schalen PP", 0),  # tweede niveau: niet nodig
        ("BEK", "", "", "", "", 77),
    ]
    fake_pyodbc.results['FROM PUB."Descrip"'] = [(77, "Bekers", "N")]
    erp = OdbcErp("DSN=x", company="", adeq_connection_string="DSN=adeq")
    assert erp.article_index() == [("A1", "SCHAL"), ("A2", "")]
    assert erp.group_names() == {"SCHAL": "Schalen", "BEK": "Bekers"}


def test_production_reads_mnfordm_with_index(fake_pyodbc):
    from datetime import date

    from app.erp.odbc import OdbcErp

    fake_pyodbc.results['FROM PUB."MnfOrdM"'] = [
        (7001, "HY00002", "P", date(2026, 12, 1), date(2026, 12, 10), 50, "1", None, 1000.0, 250.0, "ST", 55102, 3),
    ]
    erp = OdbcErp("DSN=x", company="")
    orders = erp.production_orders(date(2026, 12, 1), date(2026, 12, 31))
    assert orders[0].order_num == "7001" and orders[0].customer_order == "55102" and orders[0].done_qty == 250
    sql = next(q for q, _ in fake_pyodbc.log if 'FROM PUB."MnfOrdM"' in q and "DISTINCT" not in q)
    assert '"RecCode" IN' in sql and '"MnfPlanDat" >= ?' in sql


def test_open_production_orders_join_customer_order_and_components(fake_pyodbc):
    from datetime import date

    fake_pyodbc.results['FROM PUB."MnfOrdM"'] = [
        (32908, "ZP08160", "40", date(2026, 10, 2), date(2026, 12, 20), 51, "", None, 200000.0, 0.0, "ST", 55102, 3,
         "TN", 1),
    ]
    fake_pyodbc.results['FROM PUB."OrdMst"'] = [(55102, 1234, date(2026, 10, 1))]
    fake_pyodbc.results['FROM PUB."OrdDtl"'] = [(55102, 1, None, date(2027, 1, 8), 200000.0)]
    fake_pyodbc.results['FROM PUB."CustMst"'] = [(1234, "LL")]
    fake_pyodbc.results['FROM PUB."MnfOrdC"'] = [(32908, "GR01962", 1800.0, "KG"), (32908, "", 1.0, "ST")]
    erp = OdbcErp("DSN=x", company="", mnf_type="TN", mnf_closed_status="70")
    [o] = erp.open_production_orders()
    assert (o.order_num, o.customer_name, o.received_date, o.delivery_date) == ("32908", "LL", date(2026, 10, 1),
                                                                                  date(2027, 1, 8))
    assert [c.item_num for c in o.components] == ["GR01962"]
    sql, params = next((q, p) for q, p in fake_pyodbc.log if 'FROM PUB."MnfOrdM"' in q and "DISTINCT" not in q)
    assert '"RecCode" IN' in sql and '"MnfStat" <> ?' in sql and '"MnfType" = ?' in sql
    assert params[-2:] == ("70", "TN")


def test_open_purchase_lines_only_undelivered(fake_pyodbc):
    from datetime import date

    fake_pyodbc.results['FROM PUB."PoDtl"'] = [
        (90080, 1, 77, "GR01962", 10000.0, 0.0, "KG", date(2026, 12, 1), None, date(2026, 12, 20)),
        (90079, 1, 77, "GR01962", 5000.0, 5000.0, "KG", date(2026, 11, 1), None, None),
    ]
    fake_pyodbc.results['FROM PUB."PoMst"'] = [(90080, "Pöls")]
    erp = OdbcErp("DSN=x", company="")
    [line] = erp.open_purchase_lines(["GR01962"])
    assert line.po_num == "90080" and line.supplier_name == "Pöls" and line.delivery_date == date(2026, 12, 20)
    assert erp.open_purchase_lines([]) == []


def test_open_purchase_orders_of_supplier(fake_pyodbc):
    from datetime import date

    fake_pyodbc.results['FROM PUB."PoMst"'] = [(4500231, date(2026, 11, 20), "20"), (4500100, date(2026, 10, 1), "90")]
    fake_pyodbc.results['FROM PUB."PoDtl"'] = [
        # PoNum, PoLine, ItemNum, ItemDesc1, PoQtyPur, DelvQtyPur, PurUnit, ConfDlvDat, ReqDlvDat, FullDelv, SupplNum
        (4500231, 2, "HY00002", "PP schaal", 1000.0, 0.0, "ST", None, date(2026, 12, 15), 0, 77),
        (4500231, 1, "HY00001", "PP deksel", 500.0, 500.0, "ST", None, date(2026, 12, 15), 0, 77),
        (4500231, 3, "HY00003", "PET", 100.0, 10.0, "ST", date(2026, 12, 14), None, 1, 77),
    ]
    erp = OdbcErp("DSN=x", company="", po_closed_statuses="90")
    [order] = erp.open_purchase_orders("77")
    assert order.po_num == "4500231" and [x.line for x in order.lines] == [2]
    assert order.delivery_date == date(2026, 12, 15)
    sql, params = next((s, p) for s, p in fake_pyodbc.log if 'FROM PUB."PoMst"' in s and "SELECT DISTINCT" not in s)
    assert '"RecCode" IN' in sql and '"SupplNum" = ?' in sql and 77 in params
    assert erp.open_purchase_orders("abc") == []


def test_all_open_purchase_lines(fake_pyodbc):
    from datetime import date

    fake_pyodbc.results['FROM PUB."PoMst"'] = [
        # PoNum, PoDate, PoStat, SupplNum, SupplName, SupConfNum
        (4500231, date(2026, 11, 20), "20", 77, "Pöls ", "OC1"),
        (4500100, date(2026, 10, 1), "90", 78, "Mondi", ""),
    ]
    fake_pyodbc.results['FROM PUB."PoDtl"'] = [
        # PoNum, PoLine, ItemNum, ItemDesc1, PoQtyPur, DelvQtyPur, PurUnit, ConfDlvDat, ReqDlvDat, FullDelv
        (4500231, 2, "GR01962", "Papier", 1000.0, 200.0, "KG", date(2026, 12, 18), date(2026, 12, 15), 0),
        (4500231, 1, "GR01961", "Papier", 500.0, 500.0, "KG", None, date(2026, 12, 15), 0),
        (4500231, 3, "GR01963", "Papier", 100.0, 10.0, "KG", None, None, 1),
        (4500100, 1, "GR00262", "Kraft", 100.0, 0.0, "KG", None, None, 0),
    ]
    erp = OdbcErp("DSN=x", company="", po_closed_statuses="90")
    [line] = erp.all_open_purchase_lines()
    assert (line.po_num, line.line, line.supplier_num, line.supplier_name, line.supplier_ref) == ("4500231", 2, "77", "Pöls", "OC1")
    assert line.confirmed_date == date(2026, 12, 18) and line.requested_date == date(2026, 12, 15)
    sql, params = next((s, p) for s, p in fake_pyodbc.log if 'FROM PUB."PoMst"' in s and "SELECT DISTINCT" not in s)
    assert '"RecCode" IN' in sql and '"PoDate" >= ?' in sql
    # tweede keer uit het geheugen
    before = len(fake_pyodbc.log)
    assert erp.all_open_purchase_lines()[0].po_num == "4500231" and len(fake_pyodbc.log) == before


def test_purchase_order_with_receptions(fake_pyodbc):
    from datetime import date

    fake_pyodbc.results['FROM PUB."PoMst"'] = [(4500231, 1001, date(2026, 11, 2), "Silver ", "40", "EUR", 10624.0, "AB1")]
    fake_pyodbc.results['FROM PUB."PoDtl"'] = [
        (1, "A1", "Bakje", "SP-500", 120000, 100000, 0, "ST", 0.0612, "ST", "40"),
        (2, "A2", "Folie", "SP-F40", 8000, 8000, 0, "M2", 0.41, "M2", "40"),
    ]
    fake_pyodbc.results['FROM PUB."PoRcpDtl"'] = [
        (55120, 1, "A1", "Bakje", 60000, 0, "ST"),
        (55133, 1, "A1", "Bakje", 60000, 500, "ST"),
    ]
    fake_pyodbc.results['FROM PUB."PoRcpMst"'] = [(55120, date(2026, 11, 20), "LS-1", "90"), (55133, date(2026, 11, 25), "LS-2", "90")]
    po = OdbcErp("DSN=x", company="").purchase_order("4500231")
    assert po.supplier_name == "Silver" and po.supplier_ref == "AB1"
    assert [r.rcp_num for r in po.receptions] == ["55120", "55133"] and po.receptions[1].delivery_note == "LS-2"
    assert po.lines[0].received == 119500  # som van de ontvangsten min retour
    assert po.lines[1].received == 8000  # geen ontvangstlijnen: geleverd aantal van de bestellijn
    sql = [q for q, _ in fake_pyodbc.log if 'PUB."PoRcpDtl"' in q and 'DISTINCT' not in q][0]
    assert '"PoNum" IN' in sql and '"RecCode" IN' in sql


def test_customers_turnover_and_quotes_for_reps(fake_pyodbc):
    from datetime import date

    fake_pyodbc.results['FROM PUB."CustMst"'] = [(10452.0, "Bakkerij Peeters ", 12.0, date(2026, 12, 1), 0),
                                                 (10460, "La Lorraine", 0, None, 1)]
    fake_pyodbc.results['FROM PUB."Address"'] = [(10452, "Bakkerij Peeters", "Straat", "1", "3290", "Diest", "BE", "", ""),
                                                 (12, "Jan Janssens", "", "", "", "", "", "", "")]
    fake_pyodbc.results['FROM PUB."OrdInvM"'] = [(10452, date(2026, 3, 1), 1000.0, "F"),
                                                 (10452, date(2026, 3, 2), 200.0, "C"), (0, date(2026, 3, 2), 5.0, "F")]
    fake_pyodbc.results['FROM PUB."OffMst"'] = [(2611, 1, date(2026, 11, 1), None, "10", 980.0, "", 10452),
                                                (2611, 2, date(2026, 11, 5), None, "10", 990.0, "", 10452),
                                                (2612, 1, date(2026, 11, 5), None, "10", 50.0, 55001, 10452)]
    erp = OdbcErp("DSN=x", company="", quote_closed_statuses="90")
    customers = erp.customers()
    assert [(c.customer_num, c.name, c.sales_rep, c.city) for c in customers] == [
        ("10452", "Bakkerij Peeters", "12", "Diest"), ("10460", "La Lorraine", "", "")]
    assert customers[1].blocked
    assert [(r.rep_num, r.name, r.customers) for r in erp.sales_reps()] == [("12", "Jan Janssens", 1)]
    invoices = erp.invoices_between(date(2026, 1, 1), date(2026, 12, 31))
    assert [i.amount for i in invoices] == [1000.0, -200.0]  # creditnota negatief, zonder klant weg
    quotes = {q.quote_num: q for q in erp.quotes_since(date(2026, 1, 1))}
    assert quotes["2611"].version == 2 and quotes["2611"].is_open and not quotes["2612"].is_open


def test_sales_cache_returns_old_value_and_refreshes_in_background(fake_pyodbc):
    import time as _time

    erp = OdbcErp("DSN=x", company="")
    calls = []

    def load():
        calls.append(1)
        return len(calls)

    assert erp._cached("k", 0.05, load) == 1
    _time.sleep(0.06)
    assert erp._cached("k", 0.05, load) == 1  # verouderd: meteen de oude waarde
    for _ in range(50):
        if len(calls) == 2:
            break
        _time.sleep(0.01)
    assert erp._cached("k", 10, load) == 2


def test_supplier_purchases_sales_and_types(fake_pyodbc):
    from datetime import date

    fake_pyodbc.results['FROM PUB."PoMst"'] = [(4500231, date(2026, 3, 1))]
    fake_pyodbc.results['FROM PUB."PoDtl"'] = [
        # PoNum, ItemNum, ItemDesc1, PoQtyStck, PoAmtDLc, StockUnit, SupplNum
        (4500231, "SP00412", "PP schaal", 5000.0, 300.0, "ST", 77),
        (4500231, "", "Transport", 1.0, 50.0, "", 77),
    ]
    fake_pyodbc.results['FROM PUB."OrdInvD"'] = [
        # ItemNum, InvDate, QtyDelvSt, OrdAmtDLc, LastPurLc, InvCredCde
        ("SP00412", date(2026, 4, 1), 1000.0, 90.0, 0.06, "F"),
        ("SP00412", date(2026, 4, 2), 100.0, 9.0, 0.06, "C"),
    ]
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("SP00412", "p-st ")]
    erp = OdbcErp("DSN=x", company="")
    [buy] = erp.supplier_purchases("77", date(2026, 1, 1), date(2026, 12, 31))
    assert (buy.item_num, buy.quantity, buy.amount, buy.po_date) == ("SP00412", 5000.0, 300.0, date(2026, 3, 1))
    sql, params = next((s, p) for s, p in fake_pyodbc.log if 'FROM PUB."PoMst"' in s and "SELECT DISTINCT" not in s)
    assert '"SupplNum" = ?' in sql and 77 in params
    sales = erp.item_sales(["SP00412"], date(2026, 1, 1), date(2026, 12, 31))
    assert [s.quantity for s in sales] == [1000.0, -100.0] and sales[1].amount == -9.0
    assert erp.item_types(["SP00412"]) == {"SP00412": "P-ST"}
    assert erp.supplier_purchases("abc", date(2026, 1, 1), date(2026, 12, 31)) == []
