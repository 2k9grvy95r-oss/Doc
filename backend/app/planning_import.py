"""Eenmalige overname van de planning-Excel (Tunis) in de app.

Leest per blad wat de app zelf bijhoudt; wat in Adequat staat, wordt niet overgenomen.
- "Planning machines": per POT in productie, bij de meisjes, klaar, opmerking; gele opmerking = urgent;
  de twee camionkolommen (bv. "Camion 72 (5/12) QADX-923") worden camions.
- "camion de yosra 1" / "2": paklijsten van die twee camions (zelfde volgorde als de kolommen).
- "table T": laatste vertrekdatum Tunis en opmerkingen ("SUPER URGENT" = urgent).
- "stock Ridha": papier- en filmstock in Tunis; "Wesly": papier onderweg.
- "Ideal machine" en "statistique mois": artikelfiche productie (machine, lijm, stuks per ploeg, per pallet).
- "renseignement sur les échantillons": geregistreerde runs.
Bestaande waarden in de app worden overschreven door die uit de Excel; lege Excel-cellen laten de app ongemoeid.
"""

import re
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (ArticleProduction, Machine, PaperShipment, PaperStock, PlanChange, PlanEntry, ProductionRun,
                     Truck, TruckLine)

USER = "Excel-import"
_TRUCK_HEAD = re.compile(r"camion\s+(\d+)\s*\(?\s*(\d{1,2})/(\d{1,2})\)?\s*([A-Z0-9-]+)?", re.I)
_DMY = re.compile(r"(\d{1,2})-(\d{1,2})-(\d{4})")


def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "")
    if not s or s.startswith("#"):
        return None
    try:
        return float(s.replace(".", "").replace(",", ".") if "," in s else s)
    except ValueError:
        return None


def _text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return "" if s.startswith("#") else s


def _pot(v) -> str:
    n = _num(v)
    return str(int(n)) if n and n > 0 else ""


def _item(v) -> str:
    s = _text(v).upper().replace(" ", "")
    return s if re.fullmatch(r"[A-Z]{2}\d{3,}", s) else ""


def _sheet(wb, *names):
    """Eerste blad dat met een van deze namen begint, in de volgorde van de namen."""
    for n in names:
        for ws in wb.worksheets:
            if ws.title.strip().lower().startswith(n.lower()):
                return ws
    return None


def _set(db: Session, obj, field: str, value, log_order: str = "") -> bool:
    if value is None or value == "":
        return False
    old = getattr(obj, field)
    if old == value:
        return False
    if isinstance(obj, PlanEntry):
        db.add(PlanChange(order_num=log_order, field=field, old="" if old is None else str(old), new=str(value),
                          user=USER))
    setattr(obj, field, value)
    return True


def _entry(db: Session, pot: str) -> PlanEntry:
    e = db.get(PlanEntry, pot)
    if not e:
        e = PlanEntry(order_num=pot, urgent=False, remark="", machine="", updated_by=USER)
        db.add(e)
        db.flush()
    return e


def import_planning(db: Session, path: str | Path, log=print, this_year: int | None = None) -> dict[str, int]:
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)  # niet read-only: de gele kleur (urgent) is nodig
    year = this_year or date.today().year
    counts = {"orders": 0, "camions": 0, "paklijstlijnen": 0, "stock": 0, "onderweg": 0, "artikels": 0, "machines": 0,
              "runs": 0}

    # --- Planning machines ---
    ws = _sheet(wb, "Planning machines", "Turning tabel")
    trucks: list[Truck] = []
    remarks: dict[str, list[str]] = {}
    if ws is not None:
        head = [c.value for c in ws[1]]
        for col in (19, 20):
            m = _TRUCK_HEAD.search(_text(head[col]) if len(head) > col else "")
            if not m:
                trucks.append(None)  # type: ignore[arg-type]
                continue
            number, day, month, plate = m.group(1), int(m.group(2)), int(m.group(3)), (m.group(4) or "")
            dep_year = year - 1 if month > date.today().month + 1 else year
            t = db.scalar(select(Truck).where(Truck.number == number))
            if not t:
                t = Truck(number=number, plate=plate, departure=date(dep_year, month, day), status="aangekomen",
                          remark="overgenomen uit de Excel", created_by=USER)
                db.add(t)
                db.flush()
                counts["camions"] += 1
            trucks.append(t)
        seen = set()
        for row in ws.iter_rows(min_row=2):
            pot = _pot(row[10].value)
            if not pot or pot in seen:
                continue
            seen.add(pot)
            e = _entry(db, pot)
            changed = False
            changed |= _set(db, e, "in_production", _num(row[16].value), pot)
            changed |= _set(db, e, "at_girls", _num(row[17].value), pot)
            changed |= _set(db, e, "ready", _num(row[18].value), pot)
            info = row[22]
            if _text(info.value):
                remarks.setdefault(pot, []).append(_text(info.value))
            fill = info.fill.fgColor.rgb if info.fill is not None and info.fill.fill_type else None
            if isinstance(fill, str) and fill.upper().endswith("FFFF00"):
                changed |= _set(db, e, "urgent", True, pot)
            if changed:
                e.updated_by = USER
                counts["orders"] += 1

    # --- paklijsten "camion de yosra 1/2" horen bij de twee camionkolommen ---
    for idx, name in enumerate(("camion de yosra 1", "camion de yosra 2")):
        ws = _sheet(wb, name)
        t = trucks[idx] if idx < len(trucks) else None
        if ws is None or t is None or t.lines:
            continue
        pos = 0
        for r in ws.iter_rows(min_row=2, values_only=True):
            pot, ref = _pot(r[0]), _item(r[1])
            if not (pot or ref) or not _num(r[3]):
                continue
            t.lines.append(TruckLine(
                position=pos, order_num=pot, item_num=ref, description=_text(r[2])[:255], pallets=int(_num(r[3])),
                boxes_per_pallet=int(_num(r[4]) or 0) or None, box_format=_text(r[6])[:50],
                layers=int(_num(r[7]) or 0) or None, pieces_per_box=_num(r[8]), weight_per_box=_num(r[10]),
                pallet_ids=_text(r[12]), remark=_text(r[13] if len(r) > 13 else "")[:255]))
            pos += 1
            counts["paklijstlijnen"] += 1

    # --- table T: laatste vertrek en opmerkingen ---
    ws = _sheet(wb, "table T")
    if ws is not None:
        for r in ws.iter_rows(min_row=3, values_only=True):
            pot = _pot(r[5]) if len(r) > 5 else ""
            if not pot:
                continue
            e = _entry(db, pot)
            depart = r[10]
            when = None
            if isinstance(depart, datetime):
                when = depart.date()
            elif _text(depart):
                m = _DMY.search(_text(depart))
                if m:
                    try:
                        when = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                    except ValueError:
                        when = None
                if "URGENT" in _text(depart).upper():
                    _set(db, e, "urgent", True, pot)
            _set(db, e, "latest_departure", when, pot)
            for n in (_text(r[9]), _text(r[12]), _text(r[15]) if len(r) > 15 else ""):
                if n:
                    remarks.setdefault(pot, []).append(n)

    for pot, parts in remarks.items():
        unique = list(dict.fromkeys(parts))
        e = _entry(db, pot)
        if _set(db, e, "remark", " · ".join(unique)[:2000], pot):
            counts["orders"] += 1

    # --- stock Ridha ---
    ws = _sheet(wb, "stock Ridha")
    if ws is not None:
        for r in ws.iter_rows(min_row=4, values_only=True):
            for gr, desc, width, gram, rolls, kg in ((r[0], r[1], r[2], r[3], r[5], r[6]),
                                                    (r[16], r[17], r[18], None, r[20], r[21])):
                item = _item(gr)
                if not item:
                    continue
                s = db.get(PaperStock, item) or PaperStock(item_num=item, description="", remark="")
                db.add(s)
                s.description = _text(desc)[:255] or s.description
                s.width_cm, s.grammage = _num(width), _num(gram)
                s.rolls, s.stock_kg = _num(rolls), _num(kg)
                s.updated_by = USER
                counts["stock"] += 1
        db.flush()

    # --- Wesly: papier onderweg ---
    ws = _sheet(wb, "Wesly")
    if ws is not None and not db.scalar(select(PaperShipment).where(PaperShipment.created_by == USER)):
        for r in ws.iter_rows(min_row=3, values_only=True):
            item, kg = _item(r[0]), _num(r[2])
            if item and kg:
                db.add(PaperShipment(item_num=item, description=_text(r[1])[:255], kg=kg, carrier="Wesly",
                                     sent=r[4].date() if isinstance(r[4], datetime) else None,
                                     eta=r[5].date() if len(r) > 5 and isinstance(r[5], datetime) else None,
                                     arrived=False, created_by=USER))
                counts["onderweg"] += 1

    # --- artikelfiche productie ---
    machines: set[str] = set()
    arts: dict[str, ArticleProduction] = {}

    def art(item: str) -> ArticleProduction:
        if item not in arts:
            arts[item] = db.get(ArticleProduction, item) or ArticleProduction(
                item_num=item, machine="", glue1="", glue2="", bottom_glue="", remark="")
            db.add(arts[item])
        return arts[item]

    ws = _sheet(wb, "Ideal machine")
    if ws is not None:
        for r in ws.iter_rows(min_row=2, values_only=True):
            item, mnum = _item(r[0]), _num(r[12])
            if not item or not mnum:
                continue
            a = art(item)
            a.machine = f"M{int(mnum)}"
            machines.add(a.machine)
            a.glue1 = _text(r[13]) if _text(r[13]) not in ("", "0") else a.glue1
            a.glue2 = _text(r[14]) if _text(r[14]) not in ("", "0") else a.glue2
            a.bottom_glue = _text(r[15]) if _text(r[15]) not in ("", "0") else a.bottom_glue
            a.updated_by = USER
    ws = _sheet(wb, "statistique mois")
    if ws is not None:
        for r in ws.iter_rows(min_row=2, values_only=True):
            item = _item(r[0])
            per_shift, per_pallet = _num(r[4]), _num(r[5])
            if item and (per_shift or per_pallet):
                a = art(item)
                a.pieces_per_shift = per_shift or a.pieces_per_shift
                a.pieces_per_pallet = per_pallet or a.pieces_per_pallet
                a.updated_by = USER
    counts["artikels"] = len(arts)

    # --- runs ---
    ws = _sheet(wb, "renseignement")
    if ws is not None and not db.scalar(select(ProductionRun).where(ProductionRun.created_by == USER)):
        for r in ws.iter_rows(min_row=2, values_only=True):
            machine, item, qty = _text(r[0]).upper(), _item(r[1]), _num(r[22])
            if not re.fullmatch(r"M\d+", machine) or not item or not qty:
                continue
            machines.add(machine)
            raw = r[23]
            run_year = int(_num(r[39]) or 0) if len(r) > 39 else 0
            run_year = run_year if 2000 <= run_year <= 2100 else 0
            if isinstance(raw, datetime) and raw.year >= 2000:
                day, note = raw.date(), ""
            else:
                day = date(run_year or year, 1, 1)
                note = f"datum in de Excel onvolledig ({raw.day if isinstance(raw, datetime) else _text(raw)})"
            db.add(ProductionRun(
                machine=machine, item_num=item, order_num=_pot(r[5]), day=day, quantity=qty, hours=_num(r[24]),
                waste_kg=_num(r[25]), hot_glue=_text(r[7]) or _text(r[6]), soft_glue=_text(r[9]) or _text(r[8]),
                bottom_glue=_text(r[11]) or _text(r[10]), paraffin=_text(r[15]) if _text(r[15]) != "0" else "",
                film=_text(r[37]) if _text(r[37]) != "0" else "", paper=_text(r[35]), remark=note,
                created_by=USER))
            counts["runs"] += 1

    for code in sorted(machines):
        if not db.get(Machine, code):
            db.add(Machine(code=code, name="", active=True))
            counts["machines"] += 1

    for k, v in counts.items():
        log(f"{k}: {v}")
    return counts
