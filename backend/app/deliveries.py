"""Leveringsslots: tijdslots per dag, capaciteit per poort en het kiezen van een poort.

Elke poort heeft per tijdslot een maximum aantal paletten en containers. Een levering neemt
plaats in op één poort en één slot. De leverancier kiest het slot, de app kiest de poort.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Delivery, DockConfig, DockGate

STATUSES = ["gepland", "aangekomen", "gelost", "no_show", "geannuleerd"]
# Deze leveringen nemen geen plaats meer in.
FREE_STATUSES = {"geannuleerd"}
GATE_KINDS = ["vrachtwagen", "container", "gemengd"]
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def valid_time(value: str) -> bool:
    return bool(_TIME.match(value or ""))


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def get_config(db: Session) -> DockConfig:
    cfg = db.get(DockConfig, 1)
    if cfg is None:
        cfg = DockConfig(id=1)
        db.add(cfg)
        db.commit()
        db.refresh(cfg)
    return cfg


def parse_breaks(text: str) -> list[tuple[int, int]]:
    out = []
    for part in re.split(r"[,;\n]", text or ""):
        m = re.match(r"^\s*(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})\s*$", part)
        if m:
            a, b = (x.zfill(5) for x in m.groups())
            if valid_time(a) and valid_time(b) and _minutes(a) < _minutes(b):
                out.append((_minutes(a), _minutes(b)))
    return out


def closed_days(cfg: DockConfig) -> dict[date, str]:
    out: dict[date, str] = {}
    for line in (cfg.closed_days or "").splitlines():
        m = re.match(r"^\s*(\d{4}-\d{2}-\d{2})\s*(.*)$", line)
        if m:
            try:
                out[date.fromisoformat(m.group(1))] = m.group(2).strip()
            except ValueError:
                continue
    return out


def weekdays(cfg: DockConfig) -> set[int]:
    return {int(x) for x in re.findall(r"[1-7]", cfg.weekdays or "")}


def slot_times(cfg: DockConfig) -> list[str]:
    if not (valid_time(cfg.day_start) and valid_time(cfg.day_end)) or cfg.slot_minutes < 5:
        return []
    breaks = parse_breaks(cfg.breaks)
    out, t, end = [], _minutes(cfg.day_start), _minutes(cfg.day_end)
    while t + cfg.slot_minutes <= end:
        if not any(t < b_end and t + cfg.slot_minutes > b_start for b_start, b_end in breaks):
            out.append(_hhmm(t))
        t += cfg.slot_minutes
    return out


def day_closed_reason(cfg: DockConfig, day: date) -> str | None:
    """None als er die dag geleverd kan worden, anders de reden."""
    closed = closed_days(cfg)
    if day in closed:
        return closed[day] or "Gesloten"
    if day.isoweekday() not in weekdays(cfg):
        return "Geen leveringen op deze dag"
    return None


def gates(db: Session, active_only: bool = True) -> list[DockGate]:
    q = select(DockGate).order_by(DockGate.position, DockGate.id)
    if active_only:
        q = q.where(DockGate.is_active.is_(True))
    return list(db.scalars(q))


def deliveries_on(db: Session, day: date, include_cancelled: bool = False) -> list[Delivery]:
    q = select(Delivery).where(Delivery.day == day).order_by(Delivery.start, Delivery.id)
    rows = list(db.scalars(q))
    return rows if include_cancelled else [d for d in rows if d.status not in FREE_STATUSES]


@dataclass
class Usage:
    pallets: int = 0
    containers: int = 0


def usage(rows: list[Delivery], exclude_id: int | None = None) -> dict[tuple[str, int], Usage]:
    out: dict[tuple[str, int], Usage] = {}
    for d in rows:
        if d.id == exclude_id or d.status in FREE_STATUSES:
            continue
        u = out.setdefault((d.start, d.gate_id), Usage())
        u.pallets += d.pallets
        u.containers += d.containers
    return out


def fits(gate: DockGate, used: Usage, pallets: int, containers: int) -> bool:
    return used.pallets + pallets <= gate.max_pallets and used.containers + containers <= gate.max_containers


def pick_gate(all_gates: list[DockGate], used: dict[tuple[str, int], Usage], start: str, pallets: int,
              containers: int) -> DockGate | None:
    """De poort voor deze lading op dit slot.

    Zonder containers krijgen poorten zonder containerplaats voorrang, zodat de containerpoorten
    vrij blijven. Daarna de poort die het minst vrije plaats overhoudt (zo blijft er elders ruimte
    voor grote leveringen).
    """
    options = [g for g in all_gates if fits(g, used.get((start, g.id), Usage()), pallets, containers)]
    if not options:
        return None

    def rank(g: DockGate):
        u = used.get((start, g.id), Usage())
        keeps_container_gate_free = 0 if containers or g.max_containers == 0 else 1
        return (keeps_container_gate_free, g.max_containers - u.containers - containers,
                g.max_pallets - u.pallets - pallets, g.position, g.id)

    return min(options, key=rank)


def bookable_from(cfg: DockConfig, now: datetime | None = None) -> datetime:
    return (now or datetime.now()) + timedelta(hours=max(0, cfg.min_notice_hours))


def bookable_days(cfg: DockConfig, today: date | None = None) -> list[date]:
    today = today or date.today()
    return [today + timedelta(days=i) for i in range(0, max(1, cfg.days_ahead) + 1)]


def slots_for_supplier(db: Session, day: date, pallets: int, containers: int, now: datetime | None = None) -> dict:
    cfg = get_config(db)
    reason = day_closed_reason(cfg, day)
    today = (now or datetime.now()).date()
    if reason is None and not (today <= day <= today + timedelta(days=cfg.days_ahead)):
        reason = "Buiten de periode waarin geboekt kan worden"
    all_gates = gates(db)
    if reason is None and not all_gates:
        reason = "Er zijn nog geen poorten ingesteld"
    if reason is not None:
        return {"day": day, "closed": reason, "slots": []}
    used = usage(deliveries_on(db, day))
    earliest = bookable_from(cfg, now)
    slots = []
    for t in slot_times(cfg):
        start_dt = datetime.combine(day, datetime.strptime(t, "%H:%M").time())
        gate = pick_gate(all_gates, used, t, pallets, containers)
        # Vrije plaats aan de gekozen poort; is er geen, dan de grootste vrije plaats aan een poort.
        shown = [gate] if gate else all_gates
        free_p = max((g.max_pallets - used.get((t, g.id), Usage()).pallets for g in shown), default=0)
        free_c = max((g.max_containers - used.get((t, g.id), Usage()).containers for g in shown), default=0)
        too_soon = start_dt < earliest
        slots.append({
            "start": t,
            "available": gate is not None and not too_soon,
            "too_soon": too_soon,
            "reason": "Te kort op voorhand" if too_soon else ("" if gate else "Volzet voor deze lading"),
            "gate": gate.name if gate and not too_soon else "",
            "free_pallets": max(0, free_p),
            "free_containers": max(0, free_c),
        })
    return {"day": day, "closed": None, "slots": slots}


def reference(d: Delivery) -> str:
    return f"LS-{d.created_at.year if d.created_at else date.today().year}-{d.id:04d}"
