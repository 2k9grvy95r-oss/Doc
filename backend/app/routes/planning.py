"""Planning Tunis: vervangt de planning-Excel.

Wat in Adequat staat (productieorders, klantorders, grondstoffen, aankooporders) wordt alleen gelezen.
Wat Tunis bijhoudt (in productie, bij de meisjes, klaar, camions, papierstock, machines, runs) staat in de app,
met bij elke wijziging wie en wanneer.
"""

import io
import time
from urllib.parse import quote
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..features import require_feature
from ..models import (ArticleProduction, Machine, PaperShipment, PaperStock, PlanChange, PlanEntry, ProductionRun,
                      Truck, TruckLine, User)

FEATURE = "afd_productieplanning"
router = APIRouter(prefix="/api/planning", tags=["planning"])
member = require_feature(FEATURE)

TRUCK_STATUSES = ["gepland", "vertrokken", "aangekomen"]
_cache: dict[str, tuple[float, object]] = {}
CACHE_SECONDS = 300


def _cached(key: str, fn, refresh: bool = False):
    hit = _cache.get(key)
    if hit and not refresh and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    try:
        value = fn()
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    _cache[key] = (time.time(), value)
    return value


def _orders(erp: ErpSource, refresh: bool = False):
    return _cached("orders", erp.open_production_orders, refresh)


def _descriptions(erp: ErpSource, items: list[str]) -> dict[str, str]:
    key = "desc"
    known: dict[str, str] = _cache.get(key, (0, {}))[1]  # type: ignore[assignment]
    missing = sorted({i for i in items if i and i not in known})
    if missing:
        try:
            known.update(erp.describe_items(missing))
        except ErpError:
            pass
        for i in missing:
            known.setdefault(i, "")
        _cache[key] = (time.time(), known)
    return {i: known.get(i, "") for i in items}


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "ja" if v else "nee"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _log(db: Session, user: User, field: str, old, new, order_num: str = "", truck_id: int | None = None) -> None:
    if _fmt(old) != _fmt(new):
        db.add(PlanChange(order_num=order_num, truck_id=truck_id, field=field, old=_fmt(old), new=_fmt(new),
                          user=user.name))


def _avg_per_shift(db: Session) -> dict[str, float]:
    """Gemiddelde stuks per ploeg van 8 uur per artikel, uit de geregistreerde runs."""
    totals: dict[str, list[float]] = {}
    for item, qty, hours in db.execute(select(ProductionRun.item_num, ProductionRun.quantity, ProductionRun.hours)):
        if hours:
            t = totals.setdefault(item, [0.0, 0.0])
            t[0] += qty
            t[1] += hours
    return {k: q / h * 8 for k, (q, h) in totals.items() if h}


def _open_truck_qty(db: Session) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    rows = db.execute(select(TruckLine, Truck).join(Truck)).all()
    for line, truck in rows:
        if not line.order_num:
            continue
        pieces = (line.pallets or 0) * (line.boxes_per_pallet or 0) * (line.pieces_per_box or 0)
        out.setdefault(line.order_num, []).append(
            {"truck_id": truck.id, "number": truck.number, "status": truck.status, "pieces": pieces,
             "departure": truck.departure.isoformat() if truck.departure else None})
    return out


# ---------- Orders ----------

class EntryIn(BaseModel):
    in_production: float | None = None
    at_girls: float | None = None
    ready: float | None = None
    urgent: bool | None = None
    remark: str | None = None
    latest_departure: date | None = None
    machine: str | None = None
    sequence: int | None = None


ENTRY_FIELDS = list(EntryIn.model_fields)


def _entry_dict(e: PlanEntry | None) -> dict:
    if not e:
        return {f: (False if f == "urgent" else "" if f in ("remark", "machine") else None) for f in ENTRY_FIELDS} | {
            "updated_by": "", "updated_at": None}
    return {f: getattr(e, f) for f in ENTRY_FIELDS} | {"updated_by": e.updated_by, "updated_at": e.updated_at}


def _order_rows(db: Session, erp: ErpSource, refresh: bool = False) -> list[dict]:
    orders = _orders(erp, refresh)
    entries = {e.order_num: e for e in db.scalars(select(PlanEntry))}
    trucks = _open_truck_qty(db)
    prod = {a.item_num: a for a in db.scalars(select(ArticleProduction))}
    avg = _avg_per_shift(db)
    desc = _descriptions(erp, [o.item_num for o in orders])
    rows = []
    for o in orders:
        e = entries.get(o.order_num)
        on_trucks = trucks.get(o.order_num, [])
        travelling = sum(t["pieces"] for t in on_trucks if t["status"] != "aangekomen")
        plan, done = o.plan_qty or 0, o.done_qty or 0
        if e and e.in_production is not None:
            to_make = e.in_production
        else:
            girls, ready = ((e.at_girls or 0), (e.ready or 0)) if e else (0, 0)
            to_make = max(0.0, plan - done - girls - ready - travelling)
        a = prod.get(o.item_num)
        per_shift = (a.pieces_per_shift if a and a.pieces_per_shift else None) or avg.get(o.item_num)
        machine = (e.machine if e and e.machine else "") or (a.machine if a else "")
        rows.append(o.model_dump() | {
            "description": desc.get(o.item_num, ""),
            "entry": _entry_dict(e),
            "machine": machine,
            "trucks": on_trucks,
            "travelling": travelling,
            "to_make": to_make,
            "pieces_per_shift": per_shift,
            "shifts_needed": round(to_make / per_shift, 1) if per_shift else None,
            "pieces_per_pallet": a.pieces_per_pallet if a else None,
        })
    rows.sort(key=lambda r: (not r["entry"]["urgent"], r["delivery_date"] or date.max, r["order_num"]))
    return rows


@router.get("/orders", dependencies=[Depends(member)])
def list_orders(refresh: bool = False, db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)):
    rows = _order_rows(db, erp, refresh)
    return {
        "loaded_at": datetime.fromtimestamp(_cache["orders"][0], timezone.utc).isoformat(),
        "tiles": {
            "open": len(rows),
            "urgent": sum(1 for r in rows if r["entry"]["urgent"]),
            "at_girls": sum(r["entry"]["at_girls"] or 0 for r in rows),
            "ready": sum(r["entry"]["ready"] or 0 for r in rows),
            "travelling": sum(r["travelling"] for r in rows),
        },
        "orders": rows,
        "trucks": [{"id": t.id, "number": t.number, "status": t.status}
                   for t in db.scalars(select(Truck).where(Truck.status != "aangekomen").order_by(Truck.id))],
    }


@router.put("/orders/{order_num}")
def save_entry(order_num: str, body: EntryIn, user: User = Depends(member), db: Session = Depends(get_db)):
    e = db.get(PlanEntry, order_num)
    if not e:
        e = PlanEntry(order_num=order_num, urgent=False, remark="", machine="")
        db.add(e)
    for field in body.model_fields_set:
        value = getattr(body, field)
        if field in ("remark", "machine"):
            value = (value or "").strip()
        if field == "urgent":
            value = bool(value)
        _log(db, user, field, getattr(e, field), value, order_num=order_num)
        setattr(e, field, value)
    e.updated_by = user.name
    e.updated_at = datetime.now(timezone.utc)
    db.commit()
    return _entry_dict(e)


@router.get("/history", dependencies=[Depends(member)])
def history(order_num: str = "", truck_id: int | None = None, limit: int = Query(200, le=1000),
            db: Session = Depends(get_db)):
    q = select(PlanChange).order_by(PlanChange.at.desc(), PlanChange.id.desc()).limit(limit)
    if order_num:
        q = q.where(PlanChange.order_num == order_num)
    if truck_id is not None:
        q = q.where(PlanChange.truck_id == truck_id)
    return [{"order_num": c.order_num, "truck_id": c.truck_id, "field": c.field, "old": c.old, "new": c.new,
             "user": c.user, "at": c.at} for c in db.scalars(q)]


# ---------- Camions ----------

class TruckIn(BaseModel):
    number: str | None = None
    plate: str | None = None
    departure: date | None = None
    status: str | None = None
    remark: str | None = None


class TruckLineIn(BaseModel):
    order_num: str = ""
    item_num: str = ""
    description: str = ""
    pallets: int | None = None
    boxes_per_pallet: int | None = None
    box_format: str = ""
    layers: int | None = None
    pieces_per_box: float | None = None
    weight_per_box: float | None = None
    pallet_ids: str = ""
    remark: str = ""


LINE_FIELDS = list(TruckLineIn.model_fields)


def _line_dict(line: TruckLine) -> dict:
    boxes = (line.pallets or 0) * (line.boxes_per_pallet or 0)
    return {f: getattr(line, f) for f in LINE_FIELDS} | {
        "id": line.id, "boxes": boxes, "pieces": boxes * (line.pieces_per_box or 0),
        "weight": round(boxes * (line.weight_per_box or 0), 2)}


def _truck_dict(t: Truck, lines: bool = True) -> dict:
    ls = [_line_dict(x) for x in t.lines]
    d = {"id": t.id, "number": t.number, "plate": t.plate, "departure": t.departure, "status": t.status,
         "remark": t.remark, "created_by": t.created_by,
         "totals": {"pallets": sum(x["pallets"] or 0 for x in ls), "boxes": sum(x["boxes"] for x in ls),
                    "pieces": sum(x["pieces"] for x in ls), "weight": round(sum(x["weight"] for x in ls), 2)}}
    if lines:
        d["lines"] = ls
    return d


def _truck(db: Session, truck_id: int) -> Truck:
    t = db.get(Truck, truck_id)
    if not t:
        raise HTTPException(status_code=404, detail="Camion niet gevonden")
    return t


@router.get("/trucks", dependencies=[Depends(member)])
def list_trucks(db: Session = Depends(get_db)):
    trucks = db.scalars(select(Truck).order_by(Truck.departure.desc().nulls_first(), Truck.id.desc())).all()
    return {"statuses": TRUCK_STATUSES, "trucks": [_truck_dict(t, lines=False) for t in trucks]}


@router.post("/trucks", status_code=201)
def create_truck(body: TruckIn, user: User = Depends(member), db: Session = Depends(get_db)):
    if not (body.number or "").strip():
        raise HTTPException(status_code=400, detail="Geef het nummer van de camion")
    t = Truck(number=body.number.strip(), plate=(body.plate or "").strip(), departure=body.departure,
              status=body.status if body.status in TRUCK_STATUSES else "gepland", remark=body.remark or "",
              created_by=user.name)
    db.add(t)
    db.flush()
    _log(db, user, "camion", "", f"aangemaakt {t.number}", truck_id=t.id)
    db.commit()
    return _truck_dict(t)


@router.get("/trucks/{truck_id}", dependencies=[Depends(member)])
def get_truck(truck_id: int, db: Session = Depends(get_db)):
    return _truck_dict(_truck(db, truck_id))


@router.patch("/trucks/{truck_id}")
def update_truck(truck_id: int, body: TruckIn, user: User = Depends(member), db: Session = Depends(get_db)):
    t = _truck(db, truck_id)
    if body.status is not None and body.status not in TRUCK_STATUSES:
        raise HTTPException(status_code=400, detail="Onbekende status")
    for field in body.model_fields_set:
        value = getattr(body, field)
        if isinstance(value, str):
            value = value.strip()
        if field == "number" and not value:
            raise HTTPException(status_code=400, detail="Geef het nummer van de camion")
        _log(db, user, field, getattr(t, field), value, truck_id=t.id)
        setattr(t, field, "" if value is None and field != "departure" else value)
    db.commit()
    return _truck_dict(t)


@router.delete("/trucks/{truck_id}", status_code=204)
def delete_truck(truck_id: int, user: User = Depends(member), db: Session = Depends(get_db)):
    t = _truck(db, truck_id)
    _log(db, user, "camion", f"{t.number} ({len(t.lines)} lijnen)", "verwijderd", truck_id=t.id)
    db.delete(t)
    db.commit()


@router.put("/trucks/{truck_id}/lines")
def save_truck_lines(truck_id: int, body: list[TruckLineIn], user: User = Depends(member),
                     db: Session = Depends(get_db)):
    t = _truck(db, truck_id)
    before = "; ".join(f"{x.order_num}:{x.pallets or 0}pal" for x in t.lines)
    t.lines.clear()
    db.flush()
    for i, line in enumerate(body):
        if not (line.order_num or line.item_num):
            continue
        t.lines.append(TruckLine(position=i, **line.model_dump()))
    after = "; ".join(f"{x.order_num}:{x.pallets or 0}pal" for x in t.lines)
    _log(db, user, "paklijst", before, after, truck_id=t.id)
    db.commit()
    return _truck_dict(t)


@router.get("/trucks/{truck_id}/xlsx", dependencies=[Depends(member)])
def truck_xlsx(truck_id: int, db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    t = _truck(db, truck_id)
    d = _truck_dict(t)
    wb = Workbook()
    ws = wb.active
    ws.title = f"Camion {t.number}"[:31]
    ws.append([f"Camion {t.number}", t.plate, t.departure.strftime("%d/%m/%Y") if t.departure else ""])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    head = ["WO", "Ref", "Designation produit", "Nbre palettes", "Nbre colis/palette", "Total colis", "Format carton",
            "Nbre de couches/pal", "Nbre de sacs/colis", "Nbre de sacs total", "Poids/colis", "Poids total",
            "Palette ID", "Remarque"]
    ws.append(head)
    for c in ws[3]:
        c.font = Font(bold=True)
    for x in d["lines"]:
        ws.append([x["order_num"], x["item_num"], x["description"], x["pallets"], x["boxes_per_pallet"], x["boxes"],
                   x["box_format"], x["layers"], x["pieces_per_box"], x["pieces"], x["weight_per_box"], x["weight"],
                   x["pallet_ids"], x["remark"]])
    tot = d["totals"]
    ws.append(["Total", "", "", tot["pallets"], "", tot["boxes"], "", "", "", tot["pieces"], "", tot["weight"]])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for col, width in zip("ABCDEFGHIJKLMN", [9, 11, 28, 9, 9, 9, 13, 9, 9, 11, 9, 10, 30, 20]):
        ws.column_dimensions[col].width = width
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    name = f"Paklijst camion {t.number}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


# ---------- Papier en film ----------

class StockIn(BaseModel):
    description: str | None = None
    width_cm: float | None = None
    grammage: float | None = None
    rolls: float | None = None
    stock_kg: float | None = None
    remark: str | None = None


class ShipmentIn(BaseModel):
    item_num: str | None = None
    description: str | None = None
    kg: float | None = None
    carrier: str | None = None
    sent: date | None = None
    eta: date | None = None
    arrived: bool | None = None


def _shipment_dict(s: PaperShipment) -> dict:
    return {c: getattr(s, c) for c in ("id", "item_num", "description", "kg", "carrier", "sent", "eta", "arrived",
                                        "created_by")}


@router.get("/paper", dependencies=[Depends(member)])
def paper(refresh: bool = False, db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)):
    need: dict[str, float] = {}
    orders_for: dict[str, list[str]] = {}
    for o in _orders(erp, refresh):
        left = 1.0
        if o.plan_qty:
            left = max(0.0, 1 - (o.done_qty or 0) / o.plan_qty)
        for c in o.components:
            need[c.item_num] = need.get(c.item_num, 0) + (c.quantity or 0) * left
            orders_for.setdefault(c.item_num, []).append(o.order_num)
    stock = {s.item_num: s for s in db.scalars(select(PaperStock))}
    shipments = db.scalars(select(PaperShipment).order_by(PaperShipment.arrived, PaperShipment.eta)).all()
    route: dict[str, float] = {}
    for s in shipments:
        if not s.arrived:
            route[s.item_num] = route.get(s.item_num, 0) + s.kg
    items = sorted(set(need) | set(stock) | set(route))
    purchases = _cached("po:" + ",".join(items), lambda: erp.open_purchase_lines(items), refresh) if items else []
    ordered: dict[str, float] = {}
    for p in purchases:
        ordered[p.item_num] = ordered.get(p.item_num, 0) + max(0.0, (p.quantity or 0) - (p.delivered or 0))
    desc = _descriptions(erp, items)
    rows = []
    for item in items:
        s = stock.get(item)
        have = (s.stock_kg or 0) if s else 0
        rows.append({
            "item_num": item, "description": (s.description if s and s.description else "") or desc.get(item, ""),
            "need": round(need.get(item, 0), 1), "stock_kg": s.stock_kg if s else None,
            "rolls": s.rolls if s else None, "width_cm": s.width_cm if s else None,
            "grammage": s.grammage if s else None, "remark": s.remark if s else "",
            "updated_by": s.updated_by if s else "", "updated_at": s.updated_at if s else None,
            "en_route": round(route.get(item, 0), 1), "ordered": round(ordered.get(item, 0), 1),
            "to_send": round(max(0.0, need.get(item, 0) - have - route.get(item, 0)), 1),
            "short": round(max(0.0, need.get(item, 0) - have - route.get(item, 0) - ordered.get(item, 0)), 1),
            "orders": orders_for.get(item, []),
        })
    rows.sort(key=lambda r: (-r["short"], -r["to_send"], r["item_num"]))
    return {"rows": rows, "shipments": [_shipment_dict(s) for s in shipments],
            "purchases": [p.model_dump() for p in purchases]}


@router.put("/paper/{item_num}")
def save_stock(item_num: str, body: StockIn, user: User = Depends(member), db: Session = Depends(get_db)):
    item_num = item_num.strip().upper()
    s = db.get(PaperStock, item_num)
    if not s:
        s = PaperStock(item_num=item_num, description="", remark="")
        db.add(s)
    for field in body.model_fields_set:
        value = getattr(body, field)
        if field in ("description", "remark"):
            value = (value or "").strip()
        _log(db, user, f"stock {item_num} {field}", getattr(s, field), value)
        setattr(s, field, value)
    s.updated_by = user.name
    s.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"item_num": s.item_num, "stock_kg": s.stock_kg}


@router.post("/paper/shipments", status_code=201)
def add_shipment(body: ShipmentIn, user: User = Depends(member), db: Session = Depends(get_db)):
    if not (body.item_num or "").strip() or not body.kg:
        raise HTTPException(status_code=400, detail="Geef de GR-code en het aantal kg")
    s = PaperShipment(item_num=body.item_num.strip().upper(), description=body.description or "", kg=body.kg,
                      carrier=body.carrier or "", sent=body.sent, eta=body.eta, arrived=bool(body.arrived),
                      created_by=user.name)
    db.add(s)
    _log(db, user, "papier onderweg", "", f"{s.item_num} {s.kg:g} kg {s.carrier}")
    db.commit()
    return _shipment_dict(s)


@router.patch("/paper/shipments/{sid}")
def update_shipment(sid: int, body: ShipmentIn, user: User = Depends(member), db: Session = Depends(get_db)):
    s = db.get(PaperShipment, sid)
    if not s:
        raise HTTPException(status_code=404, detail="Niet gevonden")
    for field in body.model_fields_set:
        value = getattr(body, field)
        if value is None and field not in ("sent", "eta"):
            continue
        _log(db, user, f"papier onderweg {s.item_num} {field}", getattr(s, field), value)
        setattr(s, field, value)
    db.commit()
    return _shipment_dict(s)


@router.delete("/paper/shipments/{sid}", status_code=204)
def delete_shipment(sid: int, user: User = Depends(member), db: Session = Depends(get_db)):
    s = db.get(PaperShipment, sid)
    if s:
        _log(db, user, "papier onderweg", f"{s.item_num} {s.kg:g} kg", "verwijderd")
        db.delete(s)
        db.commit()


# ---------- Machines, artikelfiche productie en runs ----------

class MachineIn(BaseModel):
    code: str | None = None
    name: str | None = None
    active: bool | None = None


class ArticleProdIn(BaseModel):
    machine: str | None = None
    glue1: str | None = None
    glue2: str | None = None
    bottom_glue: str | None = None
    pieces_per_shift: float | None = None
    pieces_per_pallet: float | None = None
    remark: str | None = None


class RunIn(BaseModel):
    machine: str
    item_num: str
    order_num: str = ""
    day: date
    quantity: float
    hours: float | None = None
    waste_kg: float | None = None
    hot_glue: str = ""
    soft_glue: str = ""
    bottom_glue: str = ""
    paraffin: str = ""
    film: str = ""
    paper: str = ""
    remark: str = ""


def _art_dict(a: ArticleProduction) -> dict:
    return {c: getattr(a, c) for c in ("item_num", "machine", "glue1", "glue2", "bottom_glue", "pieces_per_shift",
                                        "pieces_per_pallet", "remark", "updated_by", "updated_at")}


def _run_dict(r: ProductionRun) -> dict:
    d = {c: getattr(r, c) for c in ("id", "machine", "item_num", "order_num", "day", "quantity", "hours", "waste_kg",
                                     "hot_glue", "soft_glue", "bottom_glue", "paraffin", "film", "paper", "remark",
                                     "created_by")}
    d["per_shift"] = round(r.quantity / r.hours * 8) if r.hours else None
    return d


@router.get("/machines", dependencies=[Depends(member)])
def machines(refresh: bool = False, db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)):
    ms = db.scalars(select(Machine).order_by(Machine.code)).all()
    rows = _order_rows(db, erp, refresh)
    queues: dict[str, list[dict]] = {m.code: [] for m in ms}
    unassigned = []
    for r in rows:
        item = {k: r[k] for k in ("order_num", "item_num", "description", "customer_name", "delivery_date", "to_make",
                                  "pieces_per_shift", "shifts_needed")} | {
            "sequence": r["entry"]["sequence"], "urgent": r["entry"]["urgent"],
            "latest_departure": r["entry"]["latest_departure"]}
        if r["machine"] in queues:
            queues[r["machine"]].append(item)
        elif r["to_make"]:
            unassigned.append(item | {"machine": r["machine"]})
    out = []
    for m in ms:
        q = sorted(queues[m.code], key=lambda x: (x["sequence"] is None, x["sequence"] or 0,
                                                  x["delivery_date"] or date.max))
        out.append({"code": m.code, "name": m.name, "active": m.active, "queue": q,
                    "shifts": round(sum(x["shifts_needed"] or 0 for x in q), 1)})
    return {"machines": out, "unassigned": unassigned}


@router.post("/machines", status_code=201)
def add_machine(body: MachineIn, user: User = Depends(member), db: Session = Depends(get_db)):
    code = (body.code or "").strip().upper()
    if not code:
        raise HTTPException(status_code=400, detail="Geef een code, bv. M1")
    if db.get(Machine, code):
        raise HTTPException(status_code=409, detail="Die machine bestaat al")
    db.add(Machine(code=code, name=(body.name or "").strip(), active=True))
    _log(db, user, "machine", "", f"{code} toegevoegd")
    db.commit()
    return {"code": code}


@router.patch("/machines/{code}")
def update_machine(code: str, body: MachineIn, user: User = Depends(member), db: Session = Depends(get_db)):
    m = db.get(Machine, code)
    if not m:
        raise HTTPException(status_code=404, detail="Machine niet gevonden")
    if body.name is not None:
        _log(db, user, f"machine {code} naam", m.name, body.name)
        m.name = body.name.strip()
    if body.active is not None:
        _log(db, user, f"machine {code} actief", m.active, body.active)
        m.active = body.active
    db.commit()
    return {"code": m.code, "name": m.name, "active": m.active}


@router.get("/articles", dependencies=[Depends(member)])
def list_article_production(db: Session = Depends(get_db)):
    avg = _avg_per_shift(db)
    return [_art_dict(a) | {"avg_per_shift": round(avg[a.item_num]) if a.item_num in avg else None}
            for a in db.scalars(select(ArticleProduction).order_by(ArticleProduction.item_num))]


@router.put("/articles/{item_num}")
def save_article_production(item_num: str, body: ArticleProdIn, user: User = Depends(member),
                            db: Session = Depends(get_db)):
    item_num = item_num.strip().upper()
    a = db.get(ArticleProduction, item_num)
    if not a:
        a = ArticleProduction(item_num=item_num, machine="", glue1="", glue2="", bottom_glue="", remark="")
        db.add(a)
    for field in body.model_fields_set:
        value = getattr(body, field)
        if isinstance(value, str) or (value is None and field in ("machine", "glue1", "glue2", "bottom_glue",
                                                                   "remark")):
            value = (value or "").strip()
        _log(db, user, f"artikel {item_num} {field}", getattr(a, field), value)
        setattr(a, field, value)
    a.updated_by = user.name
    a.updated_at = datetime.now(timezone.utc)
    db.commit()
    return _art_dict(a)


@router.get("/runs", dependencies=[Depends(member)])
def list_runs(machine: str = "", item_num: str = "", order_num: str = "", limit: int = Query(300, le=2000),
              db: Session = Depends(get_db)):
    q = select(ProductionRun).order_by(ProductionRun.day.desc(), ProductionRun.id.desc()).limit(limit)
    if machine:
        q = q.where(ProductionRun.machine == machine)
    if item_num:
        q = q.where(ProductionRun.item_num == item_num.upper())
    if order_num:
        q = q.where(ProductionRun.order_num == order_num)
    return [_run_dict(r) for r in db.scalars(q)]


@router.post("/runs", status_code=201)
def add_run(body: RunIn, user: User = Depends(member), db: Session = Depends(get_db)):
    if not body.machine.strip() or not body.item_num.strip() or body.quantity <= 0:
        raise HTTPException(status_code=400, detail="Geef machine, artikel en hoeveelheid")
    r = ProductionRun(**(body.model_dump() | {"machine": body.machine.strip().upper(),
                                              "item_num": body.item_num.strip().upper()}), created_by=user.name)
    db.add(r)
    db.commit()
    return _run_dict(r)


@router.delete("/runs/{rid}", status_code=204)
def delete_run(rid: int, user: User = Depends(member), db: Session = Depends(get_db)):
    r = db.get(ProductionRun, rid)
    if r:
        _log(db, user, "run", f"{r.day} {r.machine} {r.item_num} {r.quantity:g}", "verwijderd", order_num=r.order_num)
        db.delete(r)
        db.commit()
