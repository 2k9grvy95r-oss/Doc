"""Leveringsslots.

Drie delen:
- /api/leverancier/...  het portaal voor leveranciers (eigen aanmelding, los van de interne gebruikers).
  Dit deel kan later als aparte service naar buiten gezet worden (app.supplier_main).
- /api/leveringen/...   de planning per poort voor het magazijn (afdeling Magazijn).
- /api/leveringen/logins  leveranciers een aanmelding geven (alleen beheerders).
"""

from __future__ import annotations

import secrets
import string
import time
from datetime import date, datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import deliveries as slots
from ..config import get_settings
from ..db import get_db
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..features import require_feature
from ..models import Delivery, DockGate, SupplierLogin, User, _now
from ..schemas import PurchaseOrder, SupplierSummary
from ..security import ALGORITHM, hash_password, require_admin, verify_password

FEATURE = "afd_magazijn"
member = require_feature(FEATURE)

portal = APIRouter(prefix="/api/leverancier", tags=["leveranciersportaal"])
planning = APIRouter(prefix="/api/leveringen", tags=["leveringen"])


def _erp_call(fn, *args):
    try:
        return fn(*args)
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


# ---------- aanmelden als leverancier ----------

supplier_scheme = OAuth2PasswordBearer(tokenUrl="/api/leverancier/login", auto_error=False)
_failures: dict[str, list[float]] = {}
MAX_FAILURES, FAILURE_WINDOW = 5, 15 * 60


def _too_many(key: str) -> bool:
    now = time.time()
    recent = [t for t in _failures.get(key, []) if now - t < FAILURE_WINDOW]
    _failures[key] = recent
    return len(recent) >= MAX_FAILURES


def _supplier_token(login: SupplierLogin) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=get_settings().supplier_token_minutes)
    return jwt.encode({"sub": f"s:{login.id}", "typ": "leverancier", "exp": expires}, get_settings().secret_key,
                      algorithm=ALGORITHM)


def current_supplier(token: str | None = Depends(supplier_scheme), db: Session = Depends(get_db)) -> SupplierLogin:
    unauthorized = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Niet aangemeld of sessie verlopen",
                                 headers={"WWW-Authenticate": "Bearer"})
    if not token:
        raise unauthorized
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
        if payload.get("typ") != "leverancier" or not str(payload.get("sub", "")).startswith("s:"):
            raise unauthorized
        login_id = int(str(payload["sub"])[2:])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized
    login = db.get(SupplierLogin, login_id)
    if login is None or not login.is_active:
        raise unauthorized
    return login


class SupplierMe(BaseModel):
    email: str
    name: str
    supplier_num: str
    supplier_name: str
    must_change_password: bool


def _me(login: SupplierLogin) -> SupplierMe:
    return SupplierMe(email=login.email, name=login.name, supplier_num=login.supplier_num,
                      supplier_name=login.supplier_name, must_change_password=login.must_change_password)


@portal.post("/login")
def supplier_login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    email = form.username.strip().lower()
    key = f"{email}|{request.client.host if request.client else ''}"
    if _too_many(key):
        raise HTTPException(status_code=429, detail="Te veel mislukte pogingen. Probeer het over 15 minuten opnieuw.")
    login = db.scalar(select(SupplierLogin).where(SupplierLogin.email == email))
    if login is None or not login.is_active or not verify_password(form.password, login.password_hash):
        _failures.setdefault(key, []).append(time.time())
        raise HTTPException(status_code=401, detail="E-mailadres of wachtwoord klopt niet")
    _failures.pop(key, None)
    login.last_login = _now()
    db.commit()
    return {"access_token": _supplier_token(login), "token_type": "bearer"}


@portal.get("/me", response_model=SupplierMe)
def supplier_me(login: SupplierLogin = Depends(current_supplier)):
    return _me(login)


class PasswordChange(BaseModel):
    current: str
    new: str = Field(min_length=10, max_length=200)


@portal.post("/wachtwoord", response_model=SupplierMe)
def change_password(data: PasswordChange, login: SupplierLogin = Depends(current_supplier),
                    db: Session = Depends(get_db)):
    if not verify_password(data.current, login.password_hash):
        raise HTTPException(status_code=400, detail="Het huidige wachtwoord klopt niet")
    if data.new == data.current:
        raise HTTPException(status_code=400, detail="Kies een ander wachtwoord dan het huidige")
    login.password_hash = hash_password(data.new)
    login.must_change_password = False
    db.commit()
    return _me(login)


# ---------- portaal: bestelbonnen, slots en leveringen ----------


class PortalOrder(PurchaseOrder):
    booked_in: list[str] = []  # referenties van geplande leveringen met deze bestelbon


def _po_list(text: str) -> list[str]:
    return [x for x in (p.strip() for p in (text or "").split(",")) if x]


def _active_deliveries_of(db: Session, supplier_num: str) -> list[Delivery]:
    return list(db.scalars(select(Delivery).where(Delivery.supplier_num == supplier_num,
                                                  Delivery.status == "gepland").order_by(Delivery.day, Delivery.start)))


@portal.get("/bestelbonnen", response_model=list[PortalOrder])
def open_orders(login: SupplierLogin = Depends(current_supplier), db: Session = Depends(get_db),
                erp: ErpSource = Depends(get_erp)):
    orders = _erp_call(erp.open_purchase_orders, login.supplier_num)
    booked: dict[str, list[str]] = {}
    for d in _active_deliveries_of(db, login.supplier_num):
        for po in _po_list(d.po_nums):
            booked.setdefault(po, []).append(slots.reference(d))
    return [PortalOrder(**o.model_dump(), booked_in=booked.get(o.po_num, [])) for o in orders]


@portal.get("/dagen")
def bookable_days(login: SupplierLogin = Depends(current_supplier), db: Session = Depends(get_db)):
    cfg = slots.get_config(db)
    earliest = slots.bookable_from(cfg)
    times = slots.slot_times(cfg)
    out = []
    for d in slots.bookable_days(cfg):
        reason = slots.day_closed_reason(cfg, d)
        if reason is None and (not times or datetime.combine(d, datetime.strptime(times[-1], "%H:%M").time()) < earliest):
            reason = "Te kort op voorhand"
        out.append({"day": d, "closed": reason})
    return out


@portal.get("/slots")
def free_slots(day: date, pallets: int = Query(0, ge=0, le=200), containers: int = Query(0, ge=0, le=20),
               login: SupplierLogin = Depends(current_supplier), db: Session = Depends(get_db)):
    return slots.slots_for_supplier(db, day, pallets, containers)


class DeliveryOut(BaseModel):
    id: int
    reference: str
    supplier_num: str
    supplier_name: str
    day: date
    start: str
    gate_id: int
    gate: str
    pallets: int
    containers: int
    carrier: str
    plate: str
    remark: str
    po_nums: list[str]
    status: str
    created_by: str
    created_at: datetime
    updated_by: str
    arrived_at: datetime | None
    unloaded_at: datetime | None


def _out(db: Session, d: Delivery, names: dict[int, str] | None = None) -> DeliveryOut:
    if names is None:
        gate = db.get(DockGate, d.gate_id)
        gate_name = gate.name if gate else ""
    else:
        gate_name = names.get(d.gate_id, "")
    return DeliveryOut(id=d.id, reference=slots.reference(d), supplier_num=d.supplier_num,
                       supplier_name=d.supplier_name, day=d.day, start=d.start, gate_id=d.gate_id, gate=gate_name,
                       pallets=d.pallets, containers=d.containers, carrier=d.carrier, plate=d.plate,
                       remark=d.remark, po_nums=_po_list(d.po_nums), status=d.status, created_by=d.created_by,
                       created_at=d.created_at, updated_by=d.updated_by, arrived_at=d.arrived_at,
                       unloaded_at=d.unloaded_at)


class Booking(BaseModel):
    day: date
    start: str
    pallets: int = Field(0, ge=0, le=200)
    containers: int = Field(0, ge=0, le=20)
    po_nums: list[str] = Field(min_length=1, max_length=20)
    carrier: str = Field("", max_length=255)
    plate: str = Field("", max_length=50)
    remark: str = Field("", max_length=2000)


@portal.get("/leveringen", response_model=list[DeliveryOut])
def my_deliveries(login: SupplierLogin = Depends(current_supplier), db: Session = Depends(get_db)):
    rows = db.scalars(select(Delivery).where(Delivery.supplier_num == login.supplier_num,
                                             Delivery.day >= date.today() - timedelta(days=30))
                      .order_by(Delivery.day.desc(), Delivery.start.desc()))
    return [_out(db, d) for d in rows]


@portal.post("/leveringen", response_model=DeliveryOut, status_code=201)
def book(data: Booking, login: SupplierLogin = Depends(current_supplier), db: Session = Depends(get_db),
         erp: ErpSource = Depends(get_erp)):
    if data.pallets + data.containers == 0:
        raise HTTPException(status_code=400, detail="Geef het aantal paletten of containers op")
    open_pos = {o.po_num for o in _erp_call(erp.open_purchase_orders, login.supplier_num)}
    wanted = sorted({p.strip() for p in data.po_nums if p.strip()})
    unknown = [p for p in wanted if p not in open_pos]
    if not wanted or unknown:
        raise HTTPException(status_code=400, detail=f"Geen open bestelbon van ACE aan uw firma: {', '.join(unknown)}")
    offer = slots.slots_for_supplier(db, data.day, data.pallets, data.containers)
    if offer["closed"]:
        raise HTTPException(status_code=400, detail=offer["closed"])
    slot = next((s for s in offer["slots"] if s["start"] == data.start), None)
    if slot is None:
        raise HTTPException(status_code=400, detail="Dit tijdslot bestaat niet")
    if not slot["available"]:
        raise HTTPException(status_code=409, detail=f"Dit tijdslot is niet meer vrij: {slot['reason'].lower()}")
    gate = slots.pick_gate(slots.gates(db), slots.usage(slots.deliveries_on(db, data.day)), data.start,
                           data.pallets, data.containers)
    if gate is None:  # pragma: no cover - net door iemand anders genomen
        raise HTTPException(status_code=409, detail="Dit tijdslot is net volzet geraakt")
    who = f"{login.name or login.email} ({login.supplier_name})"
    d = Delivery(supplier_num=login.supplier_num, supplier_name=login.supplier_name, day=data.day, start=data.start,
                 gate_id=gate.id, pallets=data.pallets, containers=data.containers, carrier=data.carrier.strip(),
                 plate=data.plate.strip(), remark=data.remark.strip(), po_nums=",".join(wanted), created_by=who,
                 updated_by=who)
    db.add(d)
    db.commit()
    db.refresh(d)
    return _out(db, d)


@portal.post("/leveringen/{delivery_id}/annuleren", response_model=DeliveryOut)
def cancel(delivery_id: int, login: SupplierLogin = Depends(current_supplier), db: Session = Depends(get_db)):
    d = db.get(Delivery, delivery_id)
    if d is None or d.supplier_num != login.supplier_num:
        raise HTTPException(status_code=404, detail="Levering niet gevonden")
    if d.status != "gepland":
        raise HTTPException(status_code=400, detail="Deze levering kan niet meer geannuleerd worden")
    d.status = "geannuleerd"
    d.updated_by = f"{login.name or login.email} ({login.supplier_name})"
    d.updated_at = _now()
    db.commit()
    return _out(db, d)


# ---------- leverancierslogins (beheer) ----------


class LoginOut(BaseModel):
    id: int
    supplier_num: str
    supplier_name: str
    email: str
    name: str
    is_active: bool
    must_change_password: bool
    created_by: str
    created_at: datetime
    last_login: datetime | None
    password: str | None = None  # alleen meteen na aanmaken of herstellen


class LoginCreate(BaseModel):
    supplier_num: str = Field(min_length=1, max_length=20)
    supplier_name: str = Field("", max_length=255)
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field("", max_length=255)


class LoginUpdate(BaseModel):
    is_active: bool | None = None
    name: str | None = Field(None, max_length=255)
    reset_password: bool = False


def _new_password() -> str:
    alphabet = string.ascii_letters + string.digits
    alphabet = "".join(c for c in alphabet if c not in "0O1lI")
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


def _login_out(login: SupplierLogin, password: str | None = None) -> LoginOut:
    return LoginOut(id=login.id, supplier_num=login.supplier_num, supplier_name=login.supplier_name, email=login.email,
                    name=login.name, is_active=login.is_active, must_change_password=login.must_change_password,
                    created_by=login.created_by, created_at=login.created_at, last_login=login.last_login,
                    password=password)


@planning.get("/leveranciers", response_model=list[SupplierSummary])
def search_erp_suppliers(q: str = Query("", max_length=100), _: User = Depends(require_admin),
                         erp: ErpSource = Depends(get_erp)):
    return _erp_call(erp.search_suppliers, q, 50)


@planning.get("/logins", response_model=list[LoginOut])
def list_logins(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(SupplierLogin).order_by(SupplierLogin.supplier_name, SupplierLogin.email))
    return [_login_out(x) for x in rows]


@planning.post("/logins", response_model=LoginOut, status_code=201)
def create_login(data: LoginCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db),
                 erp: ErpSource = Depends(get_erp)):
    email = data.email.strip().lower()
    if db.scalar(select(SupplierLogin).where(SupplierLogin.email == email)):
        raise HTTPException(status_code=409, detail="Dit e-mailadres heeft al een aanmelding")
    name = data.supplier_name.strip()
    found = [s for s in _erp_call(erp.search_suppliers, data.supplier_num.strip(), 5)
             if s.supplier_num == data.supplier_num.strip()]
    if not found:
        raise HTTPException(status_code=400, detail="Deze leverancier staat niet in het ERP")
    name = found[0].name or name
    password = _new_password()
    login = SupplierLogin(supplier_num=data.supplier_num.strip(), supplier_name=name, email=email,
                          name=data.name.strip(), password_hash=hash_password(password), created_by=admin.name)
    db.add(login)
    db.commit()
    db.refresh(login)
    return _login_out(login, password)


@planning.put("/logins/{login_id}", response_model=LoginOut)
def update_login(login_id: int, data: LoginUpdate, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    login = db.get(SupplierLogin, login_id)
    if login is None:
        raise HTTPException(status_code=404, detail="Aanmelding niet gevonden")
    password = None
    if data.is_active is not None:
        login.is_active = data.is_active
    if data.name is not None:
        login.name = data.name.strip()
    if data.reset_password:
        password = _new_password()
        login.password_hash = hash_password(password)
        login.must_change_password = True
    db.commit()
    return _login_out(login, password)


# ---------- planning magazijn ----------


class GateIn(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    kind: str = Field("vrachtwagen", pattern="^(vrachtwagen|container|gemengd)$")
    max_pallets: int = Field(26, ge=0, le=500)
    max_containers: int = Field(0, ge=0, le=20)
    position: int = 0
    is_active: bool = True


class GateOut(GateIn):
    id: int


class ConfigIO(BaseModel):
    day_start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    day_end: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    slot_minutes: int = Field(ge=15, le=480)
    breaks: str = Field("", max_length=100)
    weekdays: str = Field(max_length=20)
    days_ahead: int = Field(ge=1, le=365)
    min_notice_hours: int = Field(ge=0, le=24 * 14)
    closed_days: str = Field("", max_length=5000)


def _gate_out(g: DockGate) -> GateOut:
    return GateOut(id=g.id, name=g.name, kind=g.kind, max_pallets=g.max_pallets, max_containers=g.max_containers,
                   position=g.position, is_active=g.is_active)


@planning.get("/poorten", response_model=list[GateOut])
def list_gates(_: User = Depends(member), db: Session = Depends(get_db)):
    return [_gate_out(g) for g in slots.gates(db, active_only=False)]


@planning.post("/poorten", response_model=GateOut, status_code=201)
def create_gate(data: GateIn, _: User = Depends(member), db: Session = Depends(get_db)):
    g = DockGate(**data.model_dump())
    db.add(g)
    db.commit()
    db.refresh(g)
    return _gate_out(g)


@planning.put("/poorten/{gate_id}", response_model=GateOut)
def update_gate(gate_id: int, data: GateIn, _: User = Depends(member), db: Session = Depends(get_db)):
    g = db.get(DockGate, gate_id)
    if g is None:
        raise HTTPException(status_code=404, detail="Poort niet gevonden")
    for k, v in data.model_dump().items():
        setattr(g, k, v)
    db.commit()
    return _gate_out(g)


@planning.get("/instellingen", response_model=ConfigIO)
def get_settings_(_: User = Depends(member), db: Session = Depends(get_db)):
    cfg = slots.get_config(db)
    return ConfigIO(day_start=cfg.day_start, day_end=cfg.day_end, slot_minutes=cfg.slot_minutes, breaks=cfg.breaks,
                    weekdays=cfg.weekdays, days_ahead=cfg.days_ahead, min_notice_hours=cfg.min_notice_hours,
                    closed_days=cfg.closed_days)


@planning.put("/instellingen", response_model=ConfigIO)
def save_settings(data: ConfigIO, _: User = Depends(member), db: Session = Depends(get_db)):
    if slots._minutes(data.day_start) >= slots._minutes(data.day_end):
        raise HTTPException(status_code=400, detail="Het einduur moet na het beginuur liggen")
    cfg = slots.get_config(db)
    for k, v in data.model_dump().items():
        setattr(cfg, k, v.strip() if isinstance(v, str) else v)
    db.commit()
    return data


@planning.get("/dag")
def day_plan(day: date, _: User = Depends(member), db: Session = Depends(get_db)):
    cfg = slots.get_config(db)
    all_gates = slots.gates(db, active_only=False)
    names = {g.id: g.name for g in all_gates}
    rows = slots.deliveries_on(db, day, include_cancelled=True)
    times = slots.slot_times(cfg)
    # Leveringen op een uur dat (na een wijziging van de instellingen) geen slot meer is, blijven zichtbaar.
    times = sorted(set(times) | {d.start for d in rows if d.status not in slots.FREE_STATUSES})
    active = [d for d in rows if d.status not in slots.FREE_STATUSES]
    shown_gates = [g for g in all_gates if g.is_active or any(d.gate_id == g.id for d in active)]
    return {
        "day": day,
        "closed": slots.day_closed_reason(cfg, day),
        "times": times,
        "gates": [_gate_out(g) for g in shown_gates],
        "deliveries": [_out(db, d, names) for d in rows],
        "totals": {
            "deliveries": len(active),
            "pallets": sum(d.pallets for d in active),
            "containers": sum(d.containers for d in active),
            "pallet_capacity": sum(g.max_pallets for g in all_gates if g.is_active) * len(slots.slot_times(cfg)),
            "container_capacity": sum(g.max_containers for g in all_gates if g.is_active) * len(slots.slot_times(cfg)),
            "arrived": sum(1 for d in active if d.status in ("aangekomen", "gelost")),
            "no_show": sum(1 for d in active if d.status == "no_show"),
        },
    }


class DeliveryUpdate(BaseModel):
    status: str | None = Field(None, pattern="^(gepland|aangekomen|gelost|no_show|geannuleerd)$")
    day: date | None = None
    start: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    gate_id: int | None = None
    pallets: int | None = Field(None, ge=0, le=200)
    containers: int | None = Field(None, ge=0, le=20)
    remark: str | None = Field(None, max_length=2000)
    force: bool = False  # ook als de poort op dat slot dan te vol zit


@planning.put("/{delivery_id}", response_model=DeliveryOut)
def update_delivery(delivery_id: int, data: DeliveryUpdate, user: User = Depends(member),
                    db: Session = Depends(get_db)):
    d = db.get(Delivery, delivery_id)
    if d is None:
        raise HTTPException(status_code=404, detail="Levering niet gevonden")
    moved = any(v is not None for v in (data.day, data.start, data.gate_id, data.pallets, data.containers))
    if moved:
        day, start = data.day or d.day, data.start or d.start
        gate = db.get(DockGate, data.gate_id or d.gate_id)
        if gate is None:
            raise HTTPException(status_code=400, detail="Poort niet gevonden")
        pallets = d.pallets if data.pallets is None else data.pallets
        containers = d.containers if data.containers is None else data.containers
        used = slots.usage(slots.deliveries_on(db, day), exclude_id=d.id).get((start, gate.id), slots.Usage())
        if not data.force and not slots.fits(gate, used, pallets, containers):
            raise HTTPException(status_code=409, detail=f"{gate.name} om {start} heeft daar geen plaats meer voor "
                                                        f"(al {used.pallets} pal en {used.containers} cont. van "
                                                        f"{gate.max_pallets} pal en {gate.max_containers} cont.)")
        d.day, d.start, d.gate_id, d.pallets, d.containers = day, start, gate.id, pallets, containers
    if data.status is not None and data.status != d.status:
        d.status = data.status
        if data.status == "aangekomen" and d.arrived_at is None:
            d.arrived_at = _now()
        if data.status == "gelost":
            d.arrived_at = d.arrived_at or _now()
            d.unloaded_at = _now()
    if data.remark is not None:
        d.remark = data.remark.strip()
    d.updated_by = user.name
    d.updated_at = _now()
    db.commit()
    return _out(db, d)
