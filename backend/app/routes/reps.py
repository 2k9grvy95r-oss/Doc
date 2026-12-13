"""Vertegenwoordigers: eigen klanten, klantfiche, cijfers en bezoekverslagen (gsm/tablet).

Welke klanten iemand ziet, staat in Beheer > Gebruikers: zijn vertegenwoordigersnummer in Adequat
(CustMst.SalesRep) en "alleen eigen klanten" of "alle vertegenwoordigers". Adequat blijft alleen-lezen;
bezoekverslagen en opvolgacties bewaart het portaal zelf.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..archive import ArchiveError, audit, read
from ..db import get_db
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..features import departments_of, effective, require_feature
from ..models import ArchiveDoc, ArchiveLink, FollowUp, User, VisitPhoto, VisitReport
from ..schemas import Customer
from ..security import get_current_user, require_admin
from .templates import download_response

router = APIRouter(prefix="/api/vertegenwoordigers", tags=["vertegenwoordigers"])
member = require_feature("afd_vertegenwoordigers")

NO_ORDER_DAYS = 60
MAX_PHOTO_BYTES = 15 * 1024 * 1024
PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}


def _erp_error(exc: ErpError) -> HTTPException:
    return HTTPException(status_code=503, detail=str(exc))


def sees_all(user: User) -> bool:
    return user.sales_scope == "all" or (user.is_admin and not user.sales_rep)


def my_customers(user: User, erp: ErpSource) -> list[Customer]:
    try:
        customers = erp.customers()
    except ErpError as exc:
        raise _erp_error(exc)
    if sees_all(user):
        return customers
    if not user.sales_rep:
        return []
    return [c for c in customers if c.sales_rep == user.sales_rep]


def _customer(user: User, erp: ErpSource, num: str) -> Customer:
    c = next((c for c in my_customers(user, erp) if c.customer_num == num), None)
    if c is None:
        raise HTTPException(status_code=404, detail="Klant niet gevonden of niet een van jouw klanten")
    return c


def _same_day_last_year(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 29 februari
        return d.replace(year=d.year - 1, day=28)


def _turnover(erp: ErpSource, nums: set[str]) -> dict[str, dict[str, float]]:
    """Per klant: omzet dit jaar, vorig jaar tot dezelfde dag, en heel vorig jaar."""
    today = date.today()
    start_last = date(today.year - 1, 1, 1)
    upto_last = _same_day_last_year(today)
    try:
        invoices = erp.invoices_between(start_last, today)
    except ErpError as exc:
        raise _erp_error(exc)
    out: dict[str, dict[str, float]] = {}
    for inv in invoices:
        if inv.customer_num not in nums:
            continue
        t = out.setdefault(inv.customer_num, {"ytd": 0.0, "last_ytd": 0.0, "last_year": 0.0})
        if inv.invoice_date.year == today.year:
            t["ytd"] += inv.amount
        else:
            t["last_year"] += inv.amount
            if inv.invoice_date <= upto_last:
                t["last_ytd"] += inv.amount
    return out


def _sum(rows: dict[str, dict[str, float]], key: str) -> float:
    return round(sum(r[key] for r in rows.values()), 2)


def _action_out(a: FollowUp) -> dict:
    today = date.today()
    return {
        "id": a.id, "title": a.title, "customer_num": a.customer_num, "customer_name": a.customer_name,
        "assignee_id": a.assignee_id, "assignee": a.assignee.name if a.assignee else "",
        "created_by_id": a.created_by_id, "created_by": a.created_by.name if a.created_by else "",
        "due_date": a.due_date, "status": a.status, "seen": a.seen, "report_id": a.report_id,
        "late": a.status != "klaar" and a.due_date is not None and a.due_date < today,
        "created_at": a.created_at, "done_at": a.done_at,
    }


def _report_out(r: VisitReport) -> dict:
    return {
        "id": r.id, "customer_num": r.customer_num, "customer_name": r.customer_name, "visit_date": r.visit_date,
        "contact": r.contact, "note": r.note, "author_id": r.author_id, "author": r.author.name if r.author else "",
        "created_at": r.created_at,
        "photos": [{"id": p.id, "filename": p.filename, "size": p.size} for p in r.photos],
        "actions": [_action_out(a) for a in r.actions],
    }


@router.get("/ik")
def who_am_i(user: User = Depends(member), erp: ErpSource = Depends(get_erp)):
    rep_name = ""
    if user.sales_rep:
        try:
            rep_name = next((r.name for r in erp.sales_reps() if r.rep_num == user.sales_rep), "")
        except ErpError:
            rep_name = ""
    return {"id": user.id, "name": user.name, "is_admin": user.is_admin, "sales_rep": user.sales_rep,
            "rep_name": rep_name, "sees_all": sees_all(user), "linked": bool(user.sales_rep) or sees_all(user)}


@router.get("/lijst", dependencies=[Depends(require_admin)])
def sales_reps(erp: ErpSource = Depends(get_erp)):
    """De vertegenwoordigers uit Adequat, om een gebruiker aan te koppelen (Beheer)."""
    try:
        return [r.model_dump() for r in erp.sales_reps()]
    except ErpError as exc:
        raise _erp_error(exc)


@router.get("/collegas")
def colleagues(db: Session = Depends(get_db), user: User = Depends(member)):
    """Wie een opvolgactie kan krijgen: alle actieve gebruikers."""
    users = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.name))
    return [{"id": u.id, "name": u.name} for u in users]


def _open_actions(db: Session, user: User) -> list[FollowUp]:
    return list(db.scalars(
        select(FollowUp).where(FollowUp.status != "klaar",
                               or_(FollowUp.assignee_id == user.id, FollowUp.created_by_id == user.id))
        .options(selectinload(FollowUp.assignee), selectinload(FollowUp.created_by))
        .order_by(FollowUp.due_date.is_(None), FollowUp.due_date, FollowUp.id)))


@router.get("/vandaag")
def today_view(db: Session = Depends(get_db), user: User = Depends(member), erp: ErpSource = Depends(get_erp)):
    customers = my_customers(user, erp)
    nums = {c.customer_num for c in customers}
    turnover = _turnover(erp, nums)
    today = date.today()
    try:
        quotes = [q for q in erp.quotes_since(today - timedelta(days=180)) if q.is_open and q.customer_num in nums]
    except ErpError as exc:
        raise _erp_error(exc)
    limit = today - timedelta(days=NO_ORDER_DAYS)
    quiet = [c for c in customers if c.last_order_date and c.last_order_date < limit]
    actions = _open_actions(db, user)
    ytd, last_ytd = _sum(turnover, "ytd"), _sum(turnover, "last_ytd")
    attention = sorted(quiet, key=lambda c: c.last_order_date or date.min)[:5]
    recent = sorted((c for c in customers if c not in attention and c.last_order_date),
                    key=lambda c: c.last_order_date, reverse=True)[:8 - len(attention)]
    return {
        "today": today,
        "linked": bool(user.sales_rep) or sees_all(user),
        "tiles": {
            "turnover_ytd": ytd, "turnover_last_ytd": last_ytd,
            "turnover_change": round((ytd - last_ytd) / last_ytd * 100, 1) if last_ytd else None,
            "open_quotes": len(quotes),
            "old_quotes": sum(1 for q in quotes if q.quote_date and q.quote_date < today - timedelta(days=30)),
            "open_actions": len(actions), "late_actions": sum(1 for a in actions if _action_out(a)["late"]),
            "quiet_customers": len(quiet), "customers": len(customers),
        },
        "actions": [_action_out(a) for a in actions[:6]],
        "customers": [{**c.model_dump(), "quiet": c in quiet,
                       "days_since_order": (today - c.last_order_date).days if c.last_order_date else None}
                      for c in attention + recent],
    }


@router.get("/klanten")
def customer_list(q: str = "", user: User = Depends(member), erp: ErpSource = Depends(get_erp)):
    customers = my_customers(user, erp)
    turnover = _turnover(erp, {c.customer_num for c in customers})
    words = q.strip().upper().split()
    today = date.today()
    out = []
    for c in customers:
        hay = f"{c.customer_num} {c.name} {c.city}".upper()
        if words and not all(w in hay for w in words):
            continue
        t = turnover.get(c.customer_num, {})
        out.append({**c.model_dump(), "turnover_ytd": round(t.get("ytd", 0.0), 2),
                    "turnover_last_ytd": round(t.get("last_ytd", 0.0), 2),
                    "days_since_order": (today - c.last_order_date).days if c.last_order_date else None,
                    "quiet": bool(c.last_order_date and (today - c.last_order_date).days > NO_ORDER_DAYS)})
    return out


def _documents(db: Session, user: User, customer_num: str, item_nums: list[str]) -> list[dict]:
    """Archiefdocumenten gekoppeld aan de klant of aan artikels die hij koopt (zoals een DoC of technische fiche)."""
    conds = [(ArchiveLink.kind == "klant") & (ArchiveLink.key == customer_num)]
    if item_nums:
        conds.append((ArchiveLink.kind == "artikel") & (ArchiveLink.key.in_(item_nums)))
    docs = db.scalars(select(ArchiveDoc).join(ArchiveLink).where(or_(*conds), ArchiveDoc.deleted.is_(False))
                      .options(selectinload(ArchiveDoc.versions), selectinload(ArchiveDoc.links)).distinct())
    allowed = None if user.is_admin else departments_of(effective(db, user))
    out = []
    for d in docs:
        if d.department and allowed is not None and d.department not in allowed:
            continue
        v = d.versions[0]
        links = [link.key for link in d.links if link.kind == "artikel" and link.key in item_nums]
        out.append({"id": d.id, "title": d.title, "doc_type": d.doc_type, "filename": v.filename,
                    "media_type": v.media_type, "size": v.size, "updated_at": d.updated_at, "items": links})
    return sorted(out, key=lambda x: (x["doc_type"], x["title"].upper()))


def _doc_allowed(db: Session, user: User, erp: ErpSource, customer_num: str, d: ArchiveDoc) -> bool:
    keys = {(link.kind, link.key) for link in d.links}
    if ("klant", customer_num) in keys:
        return True
    items = {k for kind, k in keys if kind == "artikel"}
    if not items:
        return False
    try:
        bought = {x.item_num for x in erp.customer_items(customer_num, date(date.today().year - 1, 1, 1))}
    except ErpError as exc:
        raise _erp_error(exc)
    return bool(items & bought)


@router.get("/klanten/{num}")
def customer_card(num: str, db: Session = Depends(get_db), user: User = Depends(member),
                  erp: ErpSource = Depends(get_erp)):
    base = _customer(user, erp, num)
    today = date.today()
    # De opzoekingen in Adequat tegelijk, zodat de klantfiche sneller opent.
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [pool.submit(erp.customer_detail, num),
                pool.submit(erp.customer_items, num, date(today.year - 1, 1, 1)),
                pool.submit(erp.customer_prices, num),
                pool.submit(erp.customer_orders, num, today - timedelta(days=120)),
                pool.submit(erp.customer_quotes, num, today - timedelta(days=365))]
        try:
            detail, items, prices, orders, quotes = [j.result() for j in jobs]
        except ErpError as exc:
            raise _erp_error(exc)
    t = _turnover(erp, {num}).get(num, {"ytd": 0.0, "last_ytd": 0.0, "last_year": 0.0})
    total = sum(x.amount for x in items if x.amount > 0)
    reports = db.scalars(select(VisitReport).where(VisitReport.customer_num == num)
                         .options(selectinload(VisitReport.author), selectinload(VisitReport.photos),
                                  selectinload(VisitReport.actions).selectinload(FollowUp.assignee),
                                  selectinload(VisitReport.actions).selectinload(FollowUp.created_by))
                         .order_by(VisitReport.visit_date.desc(), VisitReport.id.desc()).limit(50))
    return {
        "customer": (detail or base).model_dump(),
        "turnover": {k: round(v, 2) for k, v in t.items()},
        "top_items": [{**x.model_dump(), "share": round(x.amount / total * 100) if total and x.amount > 0 else None}
                      for x in items[:300]],
        "prices": [p.model_dump() for p in prices],
        "orders": [o.model_dump() for o in orders[:100]],
        "quotes": [q.model_dump() for q in quotes if q.is_open] + [q.model_dump() for q in quotes if not q.is_open][:50],
        "visits": [_report_out(r) for r in reports],
        "documents": _documents(db, user, num, [x.item_num for x in items]),
    }


@router.get("/klanten/{num}/documenten/{doc_id}")
def customer_document(num: str, doc_id: int, db: Session = Depends(get_db), user: User = Depends(member),
                      erp: ErpSource = Depends(get_erp)):
    _customer(user, erp, num)
    d = db.get(ArchiveDoc, doc_id)
    allowed = None if user.is_admin else departments_of(effective(db, user))
    if (d is None or d.deleted or (d.department and allowed is not None and d.department not in allowed)
            or not _doc_allowed(db, user, erp, num, d)):
        raise HTTPException(status_code=404, detail="Document niet gevonden")
    v = d.versions[0]
    try:
        content = read(v.sha256)
    except ArchiveError as exc:
        raise HTTPException(status_code=410, detail=str(exc))
    audit(db, user.name, "geopend", d.id, f"versie {v.version} (vertegenwoordiger, klant {num})")
    db.commit()
    return download_response(content, v.filename, inline=True, media_type=v.media_type)


@router.get("/cijfers")
def figures(user: User = Depends(member), erp: ErpSource = Depends(get_erp)):
    """Omzet per maand (dit jaar tegenover vorig jaar) en per klant."""
    customers = my_customers(user, erp)
    nums = {c.customer_num for c in customers}
    today = date.today()
    try:
        invoices = erp.invoices_between(date(today.year - 1, 1, 1), today)
    except ErpError as exc:
        raise _erp_error(exc)
    months = [{"month": m, "this_year": 0.0, "last_year": 0.0} for m in range(1, 13)]
    for inv in invoices:
        if inv.customer_num in nums:
            months[inv.invoice_date.month - 1]["this_year" if inv.invoice_date.year == today.year else "last_year"] += inv.amount
    for m in months:
        m["this_year"], m["last_year"] = round(m["this_year"], 2), round(m["last_year"], 2)
    turnover = _turnover(erp, nums)
    rows = [{"customer_num": c.customer_num, "name": c.name, "city": c.city,
             "ytd": round(turnover.get(c.customer_num, {}).get("ytd", 0.0), 2),
             "last_ytd": round(turnover.get(c.customer_num, {}).get("last_ytd", 0.0), 2)} for c in customers]
    rows = [r for r in rows if r["ytd"] or r["last_ytd"]]
    rows.sort(key=lambda r: -r["ytd"])
    return {"year": today.year, "months": months, "turnover_ytd": _sum(turnover, "ytd"),
            "turnover_last_ytd": _sum(turnover, "last_ytd"), "customers": rows}


# --- bezoekverslagen ---


class ActionIn(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    assignee_id: int
    due_date: date | None = None


class ReportIn(BaseModel):
    customer_num: str = Field(min_length=1, max_length=20)
    visit_date: date
    contact: str = Field("", max_length=255)
    note: str = Field("", max_length=20000)
    actions: list[ActionIn] = Field(default_factory=list, max_length=30)


class ReportUpdate(BaseModel):
    visit_date: date | None = None
    contact: str | None = Field(None, max_length=255)
    note: str | None = Field(None, max_length=20000)
    actions: list[ActionIn] = Field(default_factory=list, max_length=30)  # extra acties


def _add_actions(db: Session, user: User, report: VisitReport, actions: list[ActionIn]) -> None:
    for a in actions:
        assignee = db.get(User, a.assignee_id)
        if assignee is None or not assignee.is_active:
            raise HTTPException(status_code=400, detail="Onbekende collega voor de actie")
        db.add(FollowUp(report=report, customer_num=report.customer_num, customer_name=report.customer_name,
                        title=a.title.strip(), assignee_id=assignee.id, due_date=a.due_date, status="open",
                        seen=assignee.id == user.id, created_by_id=user.id))


def _report(db: Session, report_id: int, user: User, erp: ErpSource) -> VisitReport:
    r = db.get(VisitReport, report_id)
    if r is None:
        raise HTTPException(status_code=404, detail="Verslag niet gevonden")
    if r.author_id != user.id:
        _customer(user, erp, r.customer_num)
    return r


@router.post("/verslagen", status_code=status.HTTP_201_CREATED)
def create_report(data: ReportIn, db: Session = Depends(get_db), user: User = Depends(member),
                  erp: ErpSource = Depends(get_erp)):
    c = _customer(user, erp, data.customer_num)
    if data.visit_date > date.today() + timedelta(days=1):
        raise HTTPException(status_code=400, detail="De bezoekdatum ligt in de toekomst")
    r = VisitReport(customer_num=c.customer_num, customer_name=c.name, visit_date=data.visit_date,
                    contact=data.contact.strip(), note=data.note.strip(), author_id=user.id)
    db.add(r)
    _add_actions(db, user, r, data.actions)
    db.commit()
    db.refresh(r)
    return _report_out(r)


@router.get("/verslagen/{report_id}")
def get_report(report_id: int, db: Session = Depends(get_db), user: User = Depends(member),
               erp: ErpSource = Depends(get_erp)):
    return _report_out(_report(db, report_id, user, erp))


@router.patch("/verslagen/{report_id}")
def update_report(report_id: int, data: ReportUpdate, db: Session = Depends(get_db), user: User = Depends(member),
                  erp: ErpSource = Depends(get_erp)):
    r = _report(db, report_id, user, erp)
    if r.author_id != user.id:
        raise HTTPException(status_code=403, detail="Enkel wie het verslag schreef, kan het aanpassen")
    for key in ("visit_date", "contact", "note"):
        value = getattr(data, key)
        if value is not None:
            setattr(r, key, value.strip() if isinstance(value, str) else value)
    _add_actions(db, user, r, data.actions)
    db.commit()
    db.refresh(r)
    return _report_out(r)


@router.post("/verslagen/{report_id}/fotos", status_code=status.HTTP_201_CREATED)
async def add_photos(report_id: int, files: list[UploadFile] = File(...), db: Session = Depends(get_db),
                     user: User = Depends(member), erp: ErpSource = Depends(get_erp)):
    r = _report(db, report_id, user, erp)
    if r.author_id != user.id:
        raise HTTPException(status_code=403, detail="Enkel wie het verslag schreef, kan foto's toevoegen")
    if len(r.photos) + len(files) > 20:
        raise HTTPException(status_code=400, detail="Maximaal 20 foto's per verslag")
    for f in files:
        media = (f.content_type or "").lower()
        if media not in PHOTO_TYPES:
            raise HTTPException(status_code=400, detail=f"{f.filename}: enkel foto's (JPEG, PNG, WebP, HEIC)")
        content = await f.read(MAX_PHOTO_BYTES + 1)
        if len(content) > MAX_PHOTO_BYTES:
            raise HTTPException(status_code=400, detail=f"{f.filename} is groter dan 15 MB")
        if not content:
            raise HTTPException(status_code=400, detail=f"{f.filename} is leeg")
        db.add(VisitPhoto(report=r, filename=(f.filename or "foto.jpg")[:255], media_type=media, size=len(content),
                          content=content))
    db.commit()
    db.refresh(r)
    return _report_out(r)


@router.get("/fotos/{photo_id}")
def photo(photo_id: int, db: Session = Depends(get_db), user: User = Depends(member), erp: ErpSource = Depends(get_erp)):
    p = db.get(VisitPhoto, photo_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Foto niet gevonden")
    _report(db, p.report_id, user, erp)
    return download_response(p.content, p.filename, inline=True, media_type=p.media_type)


@router.delete("/fotos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_photo(photo_id: int, db: Session = Depends(get_db), user: User = Depends(member)):
    p = db.get(VisitPhoto, photo_id)
    if p is None or p.report.author_id != user.id:
        raise HTTPException(status_code=404, detail="Foto niet gevonden")
    db.delete(p)
    db.commit()


# --- opvolgacties: voor iedereen (de binnendienst hoeft niet bij Vertegenwoordigers te horen) ---

actions_router = APIRouter(prefix="/api/acties", tags=["acties"])


class ActionUpdate(BaseModel):
    status: str | None = Field(None, pattern="^(open|bezig|klaar)$")
    due_date: date | None = None
    assignee_id: int | None = None


@actions_router.get("/teller")
def counter(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Voor het menu: open acties voor mij, en hoeveel daarvan ik nog niet gezien heb."""
    rows = list(db.scalars(select(FollowUp).where(FollowUp.assignee_id == user.id, FollowUp.status != "klaar")))
    return {"open": len(rows), "new": sum(1 for a in rows if not a.seen)}


@actions_router.get("")
def list_actions(which: str = Query("mij", pattern="^(mij|gegeven)$"), done: bool = False,
                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Mijn acties (die ik kreeg) of de acties die ik aan anderen gaf; afgewerkte enkel met done=true."""
    q = select(FollowUp).options(selectinload(FollowUp.assignee), selectinload(FollowUp.created_by))
    if which == "mij":
        q = q.where(FollowUp.assignee_id == user.id)
    else:
        q = q.where(FollowUp.created_by_id == user.id, FollowUp.assignee_id != user.id)
    if done:
        q = q.where(FollowUp.status == "klaar").order_by(FollowUp.done_at.desc()).limit(100)
    else:
        q = q.where(FollowUp.status != "klaar").order_by(FollowUp.due_date.is_(None), FollowUp.due_date, FollowUp.id)
    return [_action_out(a) for a in db.scalars(q)]


@actions_router.post("/gezien", status_code=status.HTTP_204_NO_CONTENT)
def mark_seen(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    for a in db.scalars(select(FollowUp).where(FollowUp.assignee_id == user.id, FollowUp.seen.is_(False))):
        a.seen = True
    db.commit()


@actions_router.patch("/{action_id}")
def update_action(action_id: int, data: ActionUpdate, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    a = db.get(FollowUp, action_id)
    if a is None or user.id not in (a.assignee_id, a.created_by_id):
        raise HTTPException(status_code=404, detail="Actie niet gevonden")
    changes = data.model_dump(exclude_unset=True)
    if ("assignee_id" in changes or "due_date" in changes) and a.created_by_id != user.id:
        raise HTTPException(status_code=403, detail="Enkel wie de actie gaf, kan de persoon of datum wijzigen")
    if "status" in changes and changes["status"]:
        a.status = changes["status"]
        a.done_at = datetime.now(timezone.utc) if a.status == "klaar" else None
    if "due_date" in changes:
        a.due_date = changes["due_date"]
    if changes.get("assignee_id") and changes["assignee_id"] != a.assignee_id:
        other = db.get(User, changes["assignee_id"])
        if other is None or not other.is_active:
            raise HTTPException(status_code=400, detail="Onbekende collega")
        a.assignee_id, a.seen = other.id, other.id == user.id
    if user.id == a.assignee_id:
        a.seen = True
    db.commit()
    db.refresh(a)
    return _action_out(a)
