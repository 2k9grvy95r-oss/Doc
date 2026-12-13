"""Testgegevens voor de vertegenwoordigers (klanten, omzet, orders, offertes, prijzen)."""

from __future__ import annotations

from datetime import date, timedelta

from ..schemas import (ContactPerson, Customer, CustomerDetail, CustomerItemSales, CustomerPrice, InvoiceTotal, Quote,
                       SalesOrder, SalesRep)

_REPS = {"12": "Jan Janssens", "15": "Els Peeters"}
_CUSTOMERS = [
    ("10452", "Bakkerij Peeters", "12", "Diest", 12),
    ("10460", "La Lorraine", "12", "Ninove", 5),
    ("10471", "Traiteur De Smet", "12", "Aarschot", 64),
    ("10480", "Slagerij Willems", "15", "Leuven", 3),
    ("10495", "Delhaize Zellik", "15", "Zellik", 20),
]
_ITEMS = [("DEMO-1001", "PP bakje 500 ml transparant", 18.40, "1000 ST"),
          ("DEMO-1002", "PET folie 40 micron", 0.32, "M2"),
          ("DEMO-2001", "Kartonnen doos 40x30x20", 27.90, "100 ST")]


def _today() -> date:
    return date.today()


class DemoSalesMixin:
    def customers(self) -> list[Customer]:
        t = _today()
        return [Customer(customer_num=n, name=name, sales_rep=rep, city=city, last_order_date=t - timedelta(days=age))
                for n, name, rep, city, age in _CUSTOMERS]

    def sales_reps(self) -> list[SalesRep]:
        return [SalesRep(rep_num=k, name=v, customers=sum(1 for c in _CUSTOMERS if c[2] == k)) for k, v in _REPS.items()]

    def customer_detail(self, customer_num: str) -> CustomerDetail | None:
        c = next((c for c in self.customers() if c.customer_num == customer_num), None)
        if c is None:
            return None
        return CustomerDetail(**c.model_dump(), street="Leuvensestraat 12", zip_code="3290", country="BE",
                              phone="013 00 00 00", email="info@voorbeeld.be",
                              contacts=[ContactPerson(name="Ann Peeters", function="Zaakvoerder", mobile="0470 00 00 00",
                                                      email="ann@voorbeeld.be"),
                                        ContactPerson(name="Tom Claes", function="Aankoop", phone="013 00 00 01")])

    def invoices_between(self, date_from: date, date_to: date) -> list[InvoiceTotal]:
        out = []
        for i, (num, *_rest) in enumerate(_CUSTOMERS):
            d = date(date_from.year, 1, 5)
            k = 0
            while d <= date_to:
                if d >= date_from:
                    amount = 1500.0 + 250 * i + (k % 4) * 120 - (200 if d.year < _today().year else 0)
                    out.append(InvoiceTotal(customer_num=num, invoice_date=d, amount=amount))
                d += timedelta(days=21 + i * 3)
                k += 1
        return out

    def customer_orders(self, customer_num: str, since: date) -> list[SalesOrder]:
        t = _today()
        base = 55000 + int(customer_num) % 100 * 3
        return [SalesOrder(order_num=str(base + 2), order_date=t - timedelta(days=8), delivery_date=t + timedelta(days=4),
                           status="20", is_open=True, amount=2180.0, reference="week 51", lines=2),
                SalesOrder(order_num=str(base + 1), order_date=t - timedelta(days=30), delivery_date=t - timedelta(days=20),
                           status="70", is_open=False, amount=3410.5, lines=4)]

    def customer_quotes(self, customer_num: str, since: date) -> list[Quote]:
        t = _today()
        return [Quote(quote_num="2611", customer_num=customer_num, version=1, quote_date=t - timedelta(days=34), expire_date=t + timedelta(days=26),
                      status="10", amount=980.0, is_open=True, description="Bakpapier op rol")]

    def customer_items(self, customer_num: str, since: date) -> list[CustomerItemSales]:
        t = _today()
        return [CustomerItemSales(item_num=i, description=d, amount=round(5000 / (k + 1), 2),
                                  amount_last_year=round(4600 / (k + 1), 2), quantity=100.0 * (k + 1), unit=u,
                                  last_price=p, price_unit=u, last_date=t - timedelta(days=12 + k))
                for k, (i, d, p, u) in enumerate(_ITEMS)]

    def customer_prices(self, customer_num: str) -> list[CustomerPrice]:
        return [CustomerPrice(item_num=i, description=d, price=p, unit=u, currency="EUR",
                              valid_till=date(_today().year + 1, 3, 31))
                for i, d, p, u in _ITEMS[:2]]

    def quotes_since(self, since: date) -> list[Quote]:
        return [q for c in _CUSTOMERS[:3] for q in self.customer_quotes(c[0], since)]
