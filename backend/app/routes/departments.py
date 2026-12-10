"""Dashboards per afdeling; enkel voor wie bij de afdeling hoort (Beheer > Functies)."""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query

from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..features import require_feature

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
