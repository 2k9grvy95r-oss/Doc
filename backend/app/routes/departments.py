"""Dashboards per afdeling; enkel voor wie bij de afdeling hoort (Beheer > Functies)."""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..features import require_feature
from ..models import Delivery

router = APIRouter(prefix="/api/departments", tags=["departments"])


def _done(o) -> bool:
    return bool(o.finish_date) or (o.plan_qty is not None and (o.done_qty or 0) >= o.plan_qty > 0)


@router.get("/productieplanning", dependencies=[Depends(require_feature("afd_productieplanning"))])
def production(
    days: int = Query(14, ge=1, le=60),
    erp: ErpSource = Depends(get_erp),
):
    today = date.today()
    start = today - timedelta(days=30)  # achterstand van de voorbije maand
    end = today + timedelta(days=days)
    try:
        orders = erp.production_orders(start, end)
        load = erp.machine_load(today - timedelta(days=today.weekday()), end)
        descriptions = erp.describe_items(sorted({o.item_num for o in orders})[:500]) if orders else {}
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    week_end = today + timedelta(days=6 - today.weekday())
    late = [o for o in orders if o.plan_date and o.plan_date < today and not _done(o)]
    planned_today = [o for o in orders if o.plan_date == today]
    this_week = [o for o in orders if o.plan_date and today <= o.plan_date <= week_end and not _done(o)]
    finished_today = [o for o in orders if o.finish_date == today]
    statuses: dict[str, int] = {}
    for o in orders:
        statuses[o.status or "–"] = statuses.get(o.status or "–", 0) + 1

    def row(o):
        return {**o.model_dump(), "description": descriptions.get(o.item_num, ""), "done": _done(o),
                "late": o in late}

    upcoming = sorted([o for o in orders if o.plan_date and o.plan_date >= today] + late,
                      key=lambda o: (o.plan_date, o.order_num))
    machines: dict[str, dict] = {}
    for m in load:
        week = m.day - timedelta(days=m.day.weekday())
        entry = machines.setdefault(m.machine, {"machine": m.machine, "weeks": {}})
        w = entry["weeks"].setdefault(week.isoformat(), {"available": 0.0, "planned": 0.0})
        w["available"] += m.available
        w["planned"] += m.planned
    return {
        "today": today.isoformat(),
        "tiles": {"late": len(late), "today": len(planned_today), "this_week": len(this_week),
                  "finished_today": len(finished_today)},
        "statuses": statuses,
        "orders": [row(o) for o in upcoming[:400]],
        "machines": sorted(machines.values(), key=lambda m: m["machine"]),
    }


@router.get("/aankoop", dependencies=[Depends(require_feature("afd_aankoop"))])
def purchasing(erp: ErpSource = Depends(get_erp), db: Session = Depends(get_db)):
    """Open bestelbonnen bij alle leveranciers en wanneer ze verwacht worden.

    Verwacht = de bevestigde leverdatum van de leverancier, anders de gevraagde. Een lijn is te laat als die
    datum voorbij is. Een levering die de leverancier op een tijdslot aanmeldde (Magazijn > Leveringen) met
    het nummer van de bestelbon, staat erbij.
    """
    try:
        lines = erp.all_open_purchase_lines()
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    today = date.today()
    week_end = today + timedelta(days=6 - today.weekday())
    next_week_end = week_end + timedelta(days=7)

    slots: dict[str, list[dict]] = {}
    for d in db.scalars(select(Delivery).where(Delivery.day >= today - timedelta(days=1),
                                               Delivery.status.in_(("gepland", "aangekomen")))):
        for po in {p.strip() for p in (d.po_nums or "").replace(";", ",").split(",") if p.strip()}:
            slots.setdefault(po, []).append({"day": d.day.isoformat(), "start": d.start, "status": d.status})

    rows = []
    for x in lines:
        expected = x.confirmed_date or x.requested_date
        open_qty = None if x.ordered is None else max(0.0, x.ordered - (x.delivered or 0))
        rows.append({**x.model_dump(), "expected": expected, "open_qty": open_qty,
                     "late": bool(expected and expected < today),
                     "slots": sorted(slots.get(x.po_num, []), key=lambda s: (s["day"], s["start"]))})
    rows.sort(key=lambda r: (r["expected"] or date.max, r["supplier_name"], r["po_num"], r["line"] or 0))

    def orders(pred) -> int:
        return len({r["po_num"] for r in rows if pred(r)})

    return {
        "today": today.isoformat(),
        "week_end": week_end.isoformat(),
        "tiles": {
            "orders": orders(lambda r: True),
            "lines": len(rows),
            "suppliers": len({r["supplier_num"] or r["supplier_name"] for r in rows}),
            "late": orders(lambda r: r["late"]),
            "this_week": orders(lambda r: r["expected"] and today <= r["expected"] <= week_end),
            "next_week": orders(lambda r: r["expected"] and week_end < r["expected"] <= next_week_end),
            "unconfirmed": orders(lambda r: not r["confirmed_date"]),
            "no_date": orders(lambda r: not r["expected"]),
        },
        "lines": rows,
    }


def _period(sales, item: str, start: date, end: date) -> tuple[float, float, float | None]:
    """Verkocht aantal, omzet en laatste aankoopprijs uit de verkooplijnen van één artikel in de periode."""
    qty = revenue = 0.0
    last = None
    for s in sales.get(item, []):
        if s.inv_date and start <= s.inv_date <= end:
            qty += s.quantity
            revenue += s.amount
            last = s.last_purchase_price or last
    return qty, revenue, last


@router.get("/aankoop/rapport", dependencies=[Depends(require_feature("afd_aankoop"))])
def purchasing_report(
    supplier: str = Query(..., min_length=1),
    a_from: date = Query(...), a_to: date = Query(...),
    b_from: date = Query(...), b_to: date = Query(...),
    erp: ErpSource = Depends(get_erp),
):
    """Rapport leveranciers per artikel: aangekochte aantallen bij één leverancier in twee periodes, met marge.

    Aangekocht = de bestellijnen met een besteldatum in de periode (aantal in voorraadeenheid).
    Marge per periode = (omzet - aankoopprijs x verkocht aantal) / omzet, over alle gefactureerde verkopen van het
    artikel in die periode. Aankoopprijs = gemiddelde prijs per voorraadeenheid bij deze leverancier in die periode;
    zonder aankoop in die periode die van de andere periode, anders de laatste aankoopprijs op de verkooplijn.
    """
    for start, end in ((a_from, a_to), (b_from, b_to)):
        if start > end:
            raise HTTPException(status_code=400, detail="De begindatum ligt na de einddatum")
    try:
        buys = erp.supplier_purchases(supplier, min(a_from, b_from), max(a_to, b_to))
        items = sorted({b.item_num for b in buys})
        types = erp.item_types(items) if items else {}
        sales_rows = erp.item_sales(items, min(a_from, b_from), max(a_to, b_to)) if items else []
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    sales: dict[str, list] = {}
    for s in sales_rows:
        sales.setdefault(s.item_num, []).append(s)

    rows: dict[str, dict] = {}
    for b in buys:
        r = rows.setdefault(b.item_num, {"item_num": b.item_num, "description": b.description, "unit": b.unit,
                                         "type": types.get(b.item_num, ""), "qty_a": 0.0, "qty_b": 0.0,
                                         "amount_a": 0.0, "amount_b": 0.0})
        r["description"] = r["description"] or b.description
        for key, start, end in (("a", a_from, a_to), ("b", b_from, b_to)):
            if b.po_date and start <= b.po_date <= end:
                r[f"qty_{key}"] += b.quantity
                r[f"amount_{key}"] += b.amount

    def price(r, key):
        return r[f"amount_{key}"] / r[f"qty_{key}"] if r[f"qty_{key}"] else None

    totals = {k: 0.0 for k in ("qty_a", "qty_b", "revenue_a", "revenue_b", "cost_a", "cost_b")}
    for r in rows.values():
        r["stop"] = r["type"] == "STOP"
        r["change"] = round((r["qty_b"] - r["qty_a"]) / r["qty_a"] * 100, 1) if r["qty_a"] else None
        for key, start, end, other in (("a", a_from, a_to, "b"), ("b", b_from, b_to, "a")):
            sold, revenue, last = _period(sales, r["item_num"], start, end)
            p = price(r, key) or price(r, other) or last
            r[f"price_{key}"] = None if p is None else round(p, 5)
            r[f"sold_{key}"], r[f"revenue_{key}"] = sold, round(revenue, 2)
            r[f"margin_{key}"] = round((revenue - p * sold) / revenue * 100, 1) if revenue and p is not None else None
            totals[f"qty_{key}"] += r[f"qty_{key}"]
            if revenue and p is not None:
                totals[f"revenue_{key}"] += revenue
                totals[f"cost_{key}"] += p * sold
        r["margin_diff"] = (round(r["margin_b"] - r["margin_a"], 1)
                            if r["margin_a"] is not None and r["margin_b"] is not None else None)

    def margin(key):
        rev = totals[f"revenue_{key}"]
        return round((rev - totals[f"cost_{key}"]) / rev * 100, 1) if rev else None

    return {
        "supplier": supplier,
        "types": sorted({r["type"] for r in rows.values() if r["type"] and not r["stop"]}),
        "items": sorted(rows.values(), key=lambda r: (r["type"], r["item_num"])),
        "totals": {"qty_a": totals["qty_a"], "qty_b": totals["qty_b"], "margin_a": margin("a"),
                   "margin_b": margin("b")},
    }
