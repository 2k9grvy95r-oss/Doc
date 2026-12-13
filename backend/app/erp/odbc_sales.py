"""Verkoopgegevens per klant voor de vertegenwoordigers (odisy, alleen lezen).

Tabellen en indexen (schema-rapport ODISY 2023):
- CustMst: klant (CustNum = adresnummer, Name, SalesRep = adresnummer van de vertegenwoordiger,
  LastOrdDat, BlockOrd, VatNum). Geen index op SalesRep: we lezen alle klanten eenmaal per uur.
- Address: adres, telefoon en e-mail per adresnummer (AdrNum), ook de naam van de vertegenwoordiger.
- ContactP: contactpersonen per adres (index RecCode, Company, AdrNum).
- OrdInvM: verkoopfacturen en creditnota's (index op InvDate en op CustNum, InvDate); netto TtNetAmtLc.
- OrdInvD: factuurlijnen (index RecCode, Company, CustNum, ...): omzet per artikel, laatste prijs.
- OrdMst/OrdDtl: klantorders (index RecCode, Company, CustNum, OrdStat).
- OffMst/OffDtl: offertes (index RecCode, Company, CustNum1, OffStat, Offdate).
- CustCond: prijsafspraken (geen index op CustNum: eenmaal per uur alles met een klantnummer).

Nog na te kijken op het echte ERP: welke OrdStat/OffStat-codes "afgewerkt" betekenen
(ERP_ORDER_CLOSED_STATUSES, ERP_QUOTE_CLOSED_STATUSES), hoe InvCredCde een creditnota aanduidt
(we nemen aan: begint met C) en wat Amount/Percent in CustCond betekenen.
"""

from __future__ import annotations

import threading
import time
from datetime import date, timedelta

from ..schemas import (ContactPerson, Customer, CustomerDetail, CustomerItemSales, CustomerPrice, InvoiceTotal, Quote,
                       SalesOrder, SalesRep)

CACHE_SECONDS = 3600
INVOICE_CACHE_SECONDS = 300


def _s(value) -> str:
    return "" if value is None else str(value).strip()


def _num(value) -> str:
    """Adres- en ordernummers: 0 of leeg wordt "", anders zonder decimalen."""
    try:
        n = int(float(value))
    except (TypeError, ValueError):
        return _s(value)
    return "" if n == 0 else str(n)


def _float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _date(value):
    from datetime import datetime

    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None


def is_credit(code) -> bool:
    return _s(code).upper().startswith("C")


class SalesMixin:
    """Wordt gemengd in OdbcErp; gebruikt _cursor, _index_filter, _rows_in en _table daarvan."""

    _order_closed: set[str] = set()
    _quote_closed: set[str] = set()

    def _sales_cache(self) -> dict:
        cache = getattr(self, "_sales_cache_dict", None)
        if cache is None:
            cache = self._sales_cache_dict = {}
            self._sales_locks: dict = {}
            self._sales_refreshing: set = set()
            self._sales_guard = threading.Lock()
        return cache

    def _cached(self, key, ttl: float, load):
        """Gecachet resultaat. Is het verouderd, dan krijg je meteen de vorige waarde en wordt het
        op de achtergrond vernieuwd: niemand wacht op het ERP behalve bij de allereerste keer."""
        cache = self._sales_cache()
        hit = cache.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
        if hit:
            with self._sales_guard:
                start = key not in self._sales_refreshing
                self._sales_refreshing.add(key)
            if start:
                threading.Thread(target=self._reload, args=(key, load), daemon=True, name="erp-verkoop").start()
            return hit[1]
        return self._reload(key, load)

    def _reload(self, key, load):
        cache = self._sales_cache()
        with self._sales_guard:
            lock = self._sales_locks.setdefault(key, threading.Lock())
        try:
            with lock:
                hit = cache.get(key)
                if hit and key not in self._sales_refreshing:  # net door iemand anders geladen
                    return hit[1]
                value = load()
                cache[key] = (time.monotonic(), value)
                if len(cache) > 300:  # oude periodes en klanten opruimen
                    for k in sorted(cache, key=lambda k: cache[k][0])[:100]:
                        cache.pop(k, None)
                return value
        finally:
            with self._sales_guard:
                self._sales_refreshing.discard(key)

    def warm_sales(self) -> None:
        """Op de achtergrond (elke 5 minuten): alles wat Vandaag, Klanten en Cijfers nodig hebben."""
        today = date.today()
        self.customers()
        self.sales_reps()
        self.invoices_between(date(today.year - 1, 1, 1), today)
        self.quotes_since(today - timedelta(days=180))
        self._all_prices()

    # --- klanten en vertegenwoordigers ---

    def _addresses(self, cur, nums: list[int]) -> dict[str, tuple]:
        rows = self._rows_in(cur, "Address", '"AdrNum", "Name", "Address", "StreetNum", "ZipCode", "City", "Country", '
                             '"PhoneNum", "EMailAddr"', "AdrNum", nums)
        return {_num(r[0]): r for r in rows}

    def _load_customers(self) -> list[Customer]:
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "CustMst", active_only=True)
            cur.execute(f'SELECT "CustNum", "Name", "SalesRep", "LastOrdDat", "BlockOrd" '
                        f'FROM {self._table("CustMst")} WHERE {where}', *params)
            rows = cur.fetchall()
            nums = sorted({int(float(r[0])) for r in rows if _num(r[0])})
            addresses = self._addresses(cur, nums)
        out: dict[str, Customer] = {}
        for num, name, rep, last, blocked in rows:
            key = _num(num)
            if not key or key in out:
                continue
            adr = addresses.get(key)
            out[key] = Customer(customer_num=key, name=_s(name) or (_s(adr[1]) if adr else ""), sales_rep=_num(rep),
                                city=_s(adr[5]) if adr else "", last_order_date=_date(last), blocked=bool(blocked))
        return sorted(out.values(), key=lambda c: c.name.upper())

    def customers(self) -> list[Customer]:
        return self._cached("customers", CACHE_SECONDS, self._load_customers)

    def sales_reps(self) -> list[SalesRep]:
        def load():
            counts: dict[str, int] = {}
            for c in self.customers():
                if c.sales_rep:
                    counts[c.sales_rep] = counts.get(c.sales_rep, 0) + 1
            with self._cursor() as cur:
                names = self._addresses(cur, [int(n) for n in counts])
            return sorted((SalesRep(rep_num=n, name=_s(names[n][1]) if n in names else "", customers=k)
                           for n, k in counts.items()), key=lambda r: (r.name.upper() or "~", r.rep_num))

        return self._cached("reps", CACHE_SECONDS, load)

    def customer_detail(self, customer_num: str) -> CustomerDetail | None:
        base = next((c for c in self.customers() if c.customer_num == customer_num), None)
        if base is None or not customer_num.isdigit():
            return None
        num = int(customer_num)
        with self._cursor() as cur:
            adr = self._addresses(cur, [num]).get(customer_num)
            vat = self._rows_in(cur, "CustMst", '"CustNum", "VatNum"', "CustNum", [num], active_only=True)
            contacts = self._rows_in(cur, "ContactP", '"AdrNum", "FirstName", "Name", "Function", "JobTitle", '
                                     '"BPhoneNum", "BMobile", "Email1", "ContStat"', "AdrNum", [num], active_only=True)
        detail = CustomerDetail(**base.model_dump(), vat_num=_s(vat[0][1]) if vat else "")
        if adr:
            detail.street = " ".join(x for x in (_s(adr[2]), _s(adr[3])) if x)
            detail.zip_code, detail.country = _s(adr[4]), _s(adr[6])
            detail.phone, detail.email = _s(adr[7]), _s(adr[8])
        detail.contacts = [
            ContactPerson(name=" ".join(x for x in (_s(r[1]), _s(r[2])) if x), function=_s(r[3]) or _s(r[4]),
                          phone=_s(r[5]), mobile=_s(r[6]), email=_s(r[7]))
            for r in contacts if _s(r[1]) or _s(r[2])
        ]
        return detail

    # --- omzet ---

    def invoices_between(self, date_from: date, date_to: date) -> list[InvoiceTotal]:
        def load():
            with self._cursor() as cur:
                where, params = self._index_filter(cur, "OrdInvM", active_only=True)
                cur.execute(f'SELECT "CustNum", "InvDate", "TtNetAmtLc", "InvCredCde" FROM {self._table("OrdInvM")} '
                            f'WHERE {where} AND "InvDate" >= ? AND "InvDate" <= ?', *params, date_from, date_to)
                rows = cur.fetchall()
            out = []
            for cust, day, amount, code in rows:
                amt, d = _float(amount), _date(day)
                if not _num(cust) or amt is None or d is None:
                    continue
                out.append(InvoiceTotal(customer_num=_num(cust), invoice_date=d,
                                        amount=-abs(amt) if is_credit(code) else amt))
            return out

        return self._cached(("invoices", date_from, date_to), INVOICE_CACHE_SECONDS, load)

    def customer_items(self, customer_num: str, since: date) -> list[CustomerItemSales]:
        if not customer_num.isdigit():
            return []
        return self._cached(("items", customer_num, since), INVOICE_CACHE_SECONDS,
                            lambda: self._load_customer_items(customer_num, since))

    def _load_customer_items(self, customer_num: str, since: date) -> list[CustomerItemSales]:
        this_year = date(date.today().year, 1, 1)
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "OrdInvD", active_only=True)
            cur.execute(f'SELECT "ItemNum", "ItemDesc1", "OrdAmtDLc", "QtyDelv", "SalUnit", "NetUntPric", "InvDate", '
                        f'"InvCredCde" FROM {self._table("OrdInvD")} '
                        f'WHERE {where} AND "CustNum" = ? AND "ShpNoteDat" >= ?', *params, int(customer_num), since)
            rows = cur.fetchall()
        items: dict[str, CustomerItemSales] = {}
        for item, desc, amount, qty, unit, price, day, code in rows:
            item, d = _s(item), _date(day)
            if not item or d is None:
                continue
            sign = -1 if is_credit(code) else 1
            x = items.setdefault(item, CustomerItemSales(item_num=item))
            x.description = x.description or _s(desc)
            amt = sign * abs(_float(amount) or 0.0)
            if d >= this_year:
                x.amount += amt
                x.quantity += sign * abs(_float(qty) or 0.0)
            elif d >= date(this_year.year - 1, 1, 1):
                x.amount_last_year += amt
            if sign > 0 and _float(price) and (x.last_date is None or d >= x.last_date):
                x.last_date, x.last_price, x.unit, x.price_unit = d, _float(price), _s(unit), _s(unit)
        missing = [i for i, x in items.items() if not x.description]
        if missing:
            texts = self.describe_items(missing)
            for i in missing:
                items[i].description = texts.get(i, "")
        return sorted(items.values(), key=lambda x: (-x.amount, -x.amount_last_year, x.item_num))

    # --- orders en offertes ---

    def customer_orders(self, customer_num: str, since: date) -> list[SalesOrder]:
        if not customer_num.isdigit():
            return []
        by_status = bool(self._order_closed)
        # Zonder lijst met afgewerkte fasen bepalen we "open" uit de orderlijnen, enkel voor het voorbije jaar.
        oldest = since if by_status else min(since, date.today() - timedelta(days=365))
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "OrdMst", active_only=True)
            cur.execute(f'SELECT "OrdNum", "Orddate", "ReqDlvDat", "OrdStat", "OrdAmtLc", "OrdCustRef" '
                        f'FROM {self._table("OrdMst")} WHERE {where} AND "CustNum" = ?', *params, int(customer_num))
            heads = [r for r in cur.fetchall() if _num(r[0])]
            if by_status:
                heads = [r for r in heads if (_date(r[1]) or date.min) >= oldest or _s(r[3]) not in self._order_closed]
            else:
                heads = [r for r in heads if (_date(r[1]) or date.min) >= oldest]
            lines = self._rows_in(cur, "OrdDtl", '"OrdNum", "OrdQtySal", "TotQtyDlv", "ConfDlvDat", "ReqDlvDat"', "OrdNum",
                                  [int(float(r[0])) for r in heads], active_only=True) if heads else []
        per: dict[str, list] = {}
        for r in lines:
            per.setdefault(_num(r[0]), []).append(r)
        out = []
        for num, day, req, stat, amount, ref in heads:
            key = _num(num)
            ls = per.get(key, [])
            if by_status:
                is_open = _s(stat) not in self._order_closed
            else:
                is_open = any((_float(x[1]) or 0) > (_float(x[2]) or 0) for x in ls)
            dates = [d for d in (_date(x[3]) or _date(x[4]) for x in ls) if d]
            order = SalesOrder(order_num=key, order_date=_date(day), delivery_date=min(dates) if dates else _date(req),
                               status=_s(stat), is_open=is_open, amount=_float(amount), reference=_s(ref), lines=len(ls))
            if is_open or (order.order_date or date.min) >= since:
                out.append(order)
        return sorted(out, key=lambda o: (o.order_date or date.min, o.order_num), reverse=True)

    def customer_quotes(self, customer_num: str, since: date) -> list[Quote]:
        if not customer_num.isdigit():
            return []
        today = date.today()
        with self._cursor() as cur:
            where, params = self._index_filter(cur, "OffMst", active_only=True)
            cur.execute(f'SELECT "OffNum", "Version", "Offdate", "ExpireDate", "OffStat", "OffAmtLc1", "OffCustRef", '
                        f'"OrdNum" FROM {self._table("OffMst")} WHERE {where} AND "CustNum1" = ? AND "Offdate" >= ?',
                        *params, int(customer_num), since)
            rows = [r for r in cur.fetchall() if _num(r[0])]
            first: dict[tuple[str, int], str] = {}
            open_nums = [int(float(r[0])) for r in rows if not _num(r[7])]
            if open_nums:
                for r in self._rows_in(cur, "OffDtl", '"OffNum", "Version", "Offline", "ItemDesc1", "ItemNum"', "OffNum",
                                       open_nums, active_only=True):
                    k = (_num(r[0]), int(_float(r[1]) or 0))
                    if k not in first and (_s(r[3]) or _s(r[4])):
                        first[k] = _s(r[3]) or _s(r[4])
        out = []
        for num, version, day, expire, stat, amount, ref, order in rows:
            v = int(_float(version) or 0)
            exp = _date(expire)
            is_open = not _num(order) and (exp is None or exp >= today) and _s(stat) not in self._quote_closed
            out.append(Quote(quote_num=_num(num), customer_num=customer_num, version=v, quote_date=_date(day), expire_date=exp, status=_s(stat),
                             amount=_float(amount), reference=_s(ref), order_num=_num(order), is_open=is_open,
                             description=first.get((_num(num), v), "")))
        # Van elke offerte enkel de laatste versie.
        latest: dict[str, Quote] = {}
        for q in out:
            if q.quote_num not in latest or (q.version or 0) > (latest[q.quote_num].version or 0):
                latest[q.quote_num] = q
        return sorted(latest.values(), key=lambda q: (q.quote_date or date.min, q.quote_num), reverse=True)

    def quotes_since(self, since: date) -> list[Quote]:
        def load():
            today = date.today()
            with self._cursor() as cur:
                where, params = self._index_filter(cur, "OffMst", active_only=True)
                cur.execute(f'SELECT "OffNum", "Version", "Offdate", "ExpireDate", "OffStat", "OffAmtLc1", "OrdNum", '
                            f'"CustNum1" FROM {self._table("OffMst")} WHERE {where} AND "Offdate" >= ?', *params, since)
                rows = [r for r in cur.fetchall() if _num(r[0])]
            latest: dict[str, Quote] = {}
            for num, version, day, expire, stat, amount, order, cust in rows:
                exp = _date(expire)
                q = Quote(quote_num=_num(num), customer_num=_num(cust), version=int(_float(version) or 0),
                          quote_date=_date(day), expire_date=exp, status=_s(stat), amount=_float(amount),
                          order_num=_num(order),
                          is_open=not _num(order) and (exp is None or exp >= today) and _s(stat) not in self._quote_closed)
                if q.quote_num not in latest or (q.version or 0) > (latest[q.quote_num].version or 0):
                    latest[q.quote_num] = q
            return list(latest.values())

        return self._cached(("quotes", since), INVOICE_CACHE_SECONDS, load)

    # --- prijsafspraken ---

    def _all_prices(self) -> dict[str, list[CustomerPrice]]:
        def load():
            with self._cursor() as cur:
                where, params = self._index_filter(cur, "CustCond", active_only=True)
                cur.execute(f'SELECT "CustNum", "ItemNum", "ItemDesc", "Amount", "Percent", "PriceUnit", "Currency", '
                            f'"LadderQty", "ValidFrom", "ValidTill" FROM {self._table("CustCond")} '
                            f'WHERE {where} AND "CustNum" > 0', *params)
                rows = cur.fetchall()
            out: dict[str, list[CustomerPrice]] = {}
            for r in rows:
                out.setdefault(_num(r[0]), []).append(CustomerPrice(
                    item_num=_s(r[1]), description=_s(r[2]), price=_float(r[3]) or None, percent=_float(r[4]) or None,
                    unit=_s(r[5]), currency=_s(r[6]), from_qty=_float(r[7]) or None, valid_from=_date(r[8]),
                    valid_till=_date(r[9])))
            return out

        return self._cached("prices", CACHE_SECONDS, load)

    def customer_prices(self, customer_num: str) -> list[CustomerPrice]:
        today = date.today()
        rows = [p for p in self._all_prices().get(customer_num, [])
                if (p.valid_till is None or p.valid_till >= today) and (p.price or p.percent)]
        missing = sorted({p.item_num for p in rows if p.item_num and not p.description})
        if missing:
            texts = self.describe_items(missing)
            for p in rows:
                p.description = p.description or texts.get(p.item_num, "")
        return sorted(rows, key=lambda p: (p.item_num, p.from_qty or 0))
