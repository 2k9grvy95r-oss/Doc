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
