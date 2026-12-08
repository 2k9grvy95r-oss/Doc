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


def test_connects_read_only(fake_pyodbc):
    OdbcErp("DSN=x", company="001").ping()
    assert fake_pyodbc.kwargs["readonly"] is True


def test_search_filters_on_company_and_uses_parameters(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1  ", "Bakje ", None, "VERP", "PP", "", "")]
    erp = OdbcErp("DSN=x", company="001")
    hits = erp.search_articles("bak'; DROP", limit=10)
    assert hits[0].item_num == "A1"
    assert hits[0].description2 == ""
    sql, params = fake_pyodbc.log[-1]
    assert "TOP 10" in sql and "DROP" not in sql
    assert params == ("001", "%BAK'; DROP%", "%BAK'; DROP%")


def test_detail_reads_ean_and_specs(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1", "Bakje", "", "VERP", "", "", "", "ST", 0.5, "BE")]
    fake_pyodbc.results['FROM PUB."ItemEan"'] = [("5400000000017",), ("",)]
    fake_pyodbc.results['FROM PUB."ItemGrpS"'] = [(12, 340, ""), (13, None, "70 g/m2"), (14, 341, "")]
    fake_pyodbc.results['FROM PUB."GrpSSpc"'] = [
        (12, "", "Voedselgeschiktheid", 0),
        (13, "Dikte", "", 0),
        (14, "", "", 900),
    ]
    fake_pyodbc.results['FROM PUB."GrpSSpVl"'] = [(340, "", 580492), (341, "Blauw", 0)]
    fake_pyodbc.results['FROM PUB."Descrip"'] = [(580492, "Niet voedingsgeschikt", "N"), (900, "Kleur", "N")]
    erp = OdbcErp("DSN=x", company="001", adeq_connection_string="DSN=adeq")
    art = erp.get_article("A1")
    assert art.ean_codes == ["5400000000017"]
    assert [(s.spec_id, s.name, s.value) for s in art.specifications] == [
        ("12", "Voedselgeschiktheid", "Niet voedingsgeschikt"),
        ("13", "Dikte", "70 g/m2"),
        ("14", "Kleur", "Blauw"),
    ]
    lookup_sql, lookup_params = next((q, p) for q, p in fake_pyodbc.log if 'PUB."GrpSSpc"' in q)
    assert '"Company"' not in lookup_sql and lookup_params == (12, 13, 14)
    desc_sql, desc_params = next((q, p) for q, p in fake_pyodbc.log if 'PUB."Descrip"' in q)
    assert '"Language" = ?' in desc_sql and desc_params == (900, 580492, "N")
    assert art.weight == 0.5


def test_without_adeq_values_stay_empty(fake_pyodbc):
    fake_pyodbc.results['FROM PUB."ItemMst"'] = [("A1", "Bakje", "", "", "", "", "", "ST", None, "")]
    fake_pyodbc.results['FROM PUB."ItemGrpS"'] = [(12, 340, "")]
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
