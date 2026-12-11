"""Aankoopfacturen goedkeuren en inboeken (zie app/invoices.py voor het verloop).

- Goedkeurders (functie "facturen"): hun facturen en die van wie ze vervangen.
- Inboekers (afdeling Boekhouding): overzicht, inboeken, aanvullen, instellingen per leverancier.
- Vervanging: een goedkeurder voor zichzelf, een inboeker voor elke goedkeurder.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import archive, invoices, mailbox
from ..ai import AiError, InvoiceExtraction, manual_invoice_prompt, parse_manual
from ..db import get_db, get_session_factory
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..features import effective, require_feature
from ..models import InvoiceSubstitute, InvoiceSupplier, PurchaseInvoice, User
from ..peppol import PeppolError, looks_like_ubl, parse
from ..security import get_current_user
from .common import get_ai_factory

router = APIRouter(prefix="/api/facturen", tags=["facturen"])
BOOKKEEPING = "afd_boekhouding"
member = require_feature("facturen", BOOKKEEPING)
bookkeeper = require_feature(BOOKKEEPING)
MAX_UPLOAD = 25 * 1024 * 1024


def _is_booker(db: Session, user: User) -> bool:
    return bool(effective(db, user).get(BOOKKEEPING))


def _users(db: Session) -> dict[int, str]:
    return {u.id: u.name for u in db.scalars(select(User))}


def _get(db: Session, invoice_id: int) -> PurchaseInvoice:
    inv = db.get(PurchaseInvoice, invoice_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Factuur niet gevonden")
    return inv


def _summary(db: Session, inv: PurchaseInvoice, names: dict[int, str], me: User | None = None) -> dict:
    approver = invoices.approver_id_of(db, inv)
    via = None
    if me is not None and approver is not None and approver != me.id and approver in invoices.substitutes_today(db, me.id):
        via = names.get(approver)
    return {
        "id": inv.id, "source": inv.source, "doc_type": inv.doc_type, "status": inv.status,
        "supplier_num": inv.supplier_num, "supplier_name": inv.supplier_name, "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date, "due_date": inv.due_date, "currency": inv.currency,
        "total_excl": inv.total_excl, "total_incl": inv.total_incl, "po_num": inv.po_num, "kind": inv.kind,
        "differences": sum(1 for x in inv.lines if x.match == "verschil"), "lines": len(inv.lines),
        "received_at": inv.received_at, "remark": inv.remark, "approver": names.get(approver) if approver else None,
        "on_behalf_of": via, "approved_by": inv.approved_by, "approved_at": inv.approved_at,
        "hold_by": inv.hold_by, "hold_at": inv.hold_at, "booking_number": inv.booking_number,
        "booked_by": inv.booked_by, "booked_at": inv.booked_at, "has_pdf": bool(inv.pdf_sha), "pdf_name": inv.pdf_name,
        "mail_from": inv.mail_from, "mail_subject": inv.mail_subject,
    }


def _detail(db: Session, inv: PurchaseInvoice, user: User) -> dict:
    names = _users(db)
    booker = _is_booker(db, user)
    approve = invoices.can_approve(db, user, inv)
    return {
        **_summary(db, inv, names, user),
        "supplier_vat": inv.supplier_vat, "total_vat": inv.total_vat, "payment_ref": inv.payment_ref,
        "ai_status": inv.ai_status, "ai_note": inv.ai_note, "archive_doc_id": inv.archive_doc_id,
        "lines_detail": [
            {"id": x.id, "position": x.position, "description": x.description, "item_num": x.item_num,
             "supplier_item_num": x.supplier_item_num, "quantity": x.quantity, "unit": x.unit,
             "unit_price": x.unit_price, "amount": x.amount, "po_num": x.po_num, "po_line": x.po_line,
             "ordered": x.ordered, "received": x.received, "po_price": x.po_price, "match": x.match,
             "match_note": x.match_note, "project": x.project}
            for x in inv.lines
        ],
        "events": [{"user": e.user, "action": e.action, "text": e.text, "at": e.at} for e in inv.events],
        "can_approve": approve,
        "can_release": inv.status == "op_wacht" and (booker or approve or user.is_admin),
        "can_book": booker and inv.status == "goedgekeurd",
        "can_edit": booker and inv.status in ("niet_herkend", "te_keuren", "op_wacht"),
        "can_edit_project": (approve or booker) and inv.status not in ("ingeboekt", "geweigerd"),
    }


def _may_view(db: Session, user: User, inv: PurchaseInvoice) -> None:
    if _is_booker(db, user) or user.is_admin:
        return
    approver = invoices.approver_id_of(db, inv)
    if approver is not None and approver in invoices.approvers_for(db, user):
        return
    if inv.approved_by == user.name or inv.hold_by == user.name:
        return
    raise HTTPException(status_code=403, detail="Deze factuur is niet voor jou")


# ---------- goedkeurder ----------


@router.get("/mijn")
def mine(user: User = Depends(member), db: Session = Depends(get_db)):
    names = _users(db)
    items = [_summary(db, inv, names, user) for inv in invoices.open_for(db, user)]
    replacing = [names.get(a, "?") for a in invoices.substitutes_today(db, user.id)]
    sub = invoices.active_substitute(db, user.id)
    return {
        "tiles": {
            "to_approve": sum(1 for x in items if x["status"] == "te_keuren"),
            "with_difference": sum(1 for x in items if x["status"] == "te_keuren" and x["differences"]),
            "on_hold": sum(1 for x in items if x["status"] == "op_wacht"),
        },
        "replacing": replacing,
        "my_substitute": {"name": names.get(sub.substitute_id), "date_to": sub.date_to} if sub else None,
        "invoices": items,
        "is_booker": _is_booker(db, user),
    }


@router.get("/teller")
def counter(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Aantal te goedkeuren facturen, voor de tegel op het dashboard."""
    return {"to_approve": sum(1 for inv in invoices.open_for(db, user) if inv.status == "te_keuren")}


@router.get("/{invoice_id}")
def detail(invoice_id: int, user: User = Depends(member), db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    _may_view(db, user, inv)
    return _detail(db, inv, user)


@router.get("/{invoice_id}/pdf")
def pdf(invoice_id: int, user: User = Depends(member), db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    _may_view(db, user, inv)
    if not inv.pdf_sha:
        raise HTTPException(status_code=404, detail="Er is geen pdf bij deze factuur")
    try:
        content = archive.read(inv.pdf_sha)
    except archive.ArchiveError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return Response(content, media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{inv.pdf_name or 'factuur.pdf'}"})


@router.get("/{invoice_id}/bestelbon")
def purchase_order(invoice_id: int, user: User = Depends(member), db: Session = Depends(get_db),
                   erp: ErpSource = Depends(get_erp)):
    """De bestelbon uit Adequat met zijn lijnen en de ontvangsten (recepties) die erbij horen."""
    inv = _get(db, invoice_id)
    _may_view(db, user, inv)
    if not inv.po_num.strip():
        raise HTTPException(status_code=404, detail="Er staat geen bestelbon op deze factuur")
    try:
        po = erp.purchase_order(inv.po_num.strip())
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    if po is None:
        raise HTTPException(status_code=404, detail=f"Bestelbon {inv.po_num} niet gevonden in Adequat")
    return po.model_dump()


class ProjectIn(BaseModel):
    project: str = Field("", max_length=255)


@router.put("/{invoice_id}/lijnen/{line_id}")
def set_project(invoice_id: int, line_id: int, body: ProjectIn, user: User = Depends(member),
                db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if inv.status in ("ingeboekt", "geweigerd") or not (invoices.can_approve(db, user, inv) or _is_booker(db, user)):
        raise HTTPException(status_code=403, detail="Je kan het project hier niet meer aanpassen")
    line = next((x for x in inv.lines if x.id == line_id), None)
    if line is None:
        raise HTTPException(status_code=404, detail="Lijn niet gevonden")
    line.project = body.project.strip()
    db.commit()
    return {"ok": True}


class RemarkIn(BaseModel):
    remark: str = Field("", max_length=4000)


@router.post("/{invoice_id}/goedkeuren")
def approve(invoice_id: int, body: RemarkIn, user: User = Depends(member), db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if not invoices.can_approve(db, user, inv):
        raise HTTPException(status_code=403, detail="Jij kan deze factuur niet goedkeuren")
    diffs = [x for x in inv.lines if x.match == "verschil"]
    if diffs and not body.remark.strip():
        raise HTTPException(status_code=400, detail="Er zijn verschillen: schrijf erbij waarom je toch goedkeurt")
    inv.status, inv.approved_by, inv.approved_at = "goedgekeurd", user.name, invoices.now()
    inv.remark = body.remark.strip() or inv.remark
    invoices.event(inv, user.name, "goedgekeurd" + (f" met {len(diffs)} verschil(len)" if diffs else ""), body.remark)
    db.commit()
    return _detail(db, inv, user)


@router.post("/{invoice_id}/op-wacht")
def hold(invoice_id: int, body: RemarkIn, user: User = Depends(member), db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if inv.status != "te_keuren" or not (invoices.can_approve(db, user, inv) or _is_booker(db, user)):
        raise HTTPException(status_code=403, detail="Jij kan deze factuur niet op wacht zetten")
    if not body.remark.strip():
        raise HTTPException(status_code=400, detail="Schrijf erbij waarom de factuur op wacht staat")
    inv.status, inv.hold_by, inv.hold_at, inv.remark = "op_wacht", user.name, invoices.now(), body.remark.strip()
    invoices.event(inv, user.name, "op wacht", body.remark)
    db.commit()
    return _detail(db, inv, user)


@router.post("/{invoice_id}/vrijgeven")
def release(invoice_id: int, body: RemarkIn, user: User = Depends(member), db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if inv.status != "op_wacht" or not (invoices.can_approve(db, user, inv) or _is_booker(db, user)):
        raise HTTPException(status_code=403, detail="Jij kan deze factuur niet vrijgeven")
    inv.status = "te_keuren"
    invoices.event(inv, user.name, "vrijgegeven", body.remark)
    db.commit()
    return _detail(db, inv, user)


# ---------- inboeker ----------


class BookIn(BaseModel):
    booking_number: str = Field(min_length=1, max_length=50)


@router.post("/{invoice_id}/inboeken")
def book(invoice_id: int, body: BookIn, user: User = Depends(bookkeeper), db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    if inv.status != "goedgekeurd":
        raise HTTPException(status_code=400, detail="Alleen goedgekeurde facturen kan je inboeken")
    inv.status, inv.booking_number = "ingeboekt", body.booking_number.strip()
    inv.booked_by, inv.booked_at = user.name, invoices.now()
    invoices.event(inv, user.name, "ingeboekt", inv.booking_number)
    invoices.archive_invoice(db, inv, user.name)
    db.commit()
    return _detail(db, inv, user)


@router.post("/{invoice_id}/weigeren")
def reject(invoice_id: int, body: RemarkIn, user: User = Depends(bookkeeper), db: Session = Depends(get_db)):
    """Geen factuur voor ACE, dubbel binnengekomen, ... De factuur blijft zichtbaar in de zoeklijst."""
    inv = _get(db, invoice_id)
    if inv.status == "ingeboekt":
        raise HTTPException(status_code=400, detail="Een ingeboekte factuur kan je niet weigeren")
    if not body.remark.strip():
        raise HTTPException(status_code=400, detail="Schrijf erbij waarom")
    inv.status, inv.remark = "geweigerd", body.remark.strip()
    invoices.event(inv, user.name, "geweigerd", body.remark)
    db.commit()
    return _detail(db, inv, user)


class HeaderIn(BaseModel):
    supplier_num: str | None = Field(None, max_length=20)
    supplier_name: str | None = Field(None, max_length=255)
    invoice_number: str | None = Field(None, max_length=100)
    doc_type: str | None = Field(None, pattern="^(factuur|creditnota)$")
    invoice_date: date | None = None
    due_date: date | None = None
    total_excl: float | None = None
    total_vat: float | None = None
    total_incl: float | None = None
    po_num: str | None = Field(None, max_length=50)


@router.put("/{invoice_id}")
def edit(invoice_id: int, body: HeaderIn, user: User = Depends(bookkeeper), db: Session = Depends(get_db),
         erp: ErpSource = Depends(get_erp)):
    """De inboeker vult aan of verbetert (bv. een pdf zonder Peppol); daarna wordt opnieuw vergeleken."""
    inv = _get(db, invoice_id)
    if inv.status not in ("niet_herkend", "te_keuren", "op_wacht"):
        raise HTTPException(status_code=400, detail="Deze factuur kan je niet meer aanpassen")
    data = body.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(inv, key, value.strip() if isinstance(value, str) else value)
    invoices.classify(db, erp, inv)
    invoices.event(inv, user.name, "aangepast", ", ".join(sorted(data)))
    db.commit()
    return _detail(db, inv, user)


class LineIn(BaseModel):
    description: str = Field("", max_length=2000)
    item_num: str = Field("", max_length=50)
    quantity: float | None = None
    unit_price: float | None = None
    amount: float | None = None
    po_line: int | None = None


@router.put("/{invoice_id}/lijnen")
def set_lines(invoice_id: int, lines: list[LineIn], user: User = Depends(bookkeeper), db: Session = Depends(get_db),
              erp: ErpSource = Depends(get_erp)):
    """Lijnen invullen voor een pdf-factuur (bij Peppol staan ze er al)."""
    inv = _get(db, invoice_id)
    if inv.status not in ("niet_herkend", "te_keuren", "op_wacht"):
        raise HTTPException(status_code=400, detail="Deze factuur kan je niet meer aanpassen")
    projects = {x.position: x.project for x in inv.lines}
    from ..models import PurchaseInvoiceLine

    inv.lines.clear()
    db.flush()
    for i, ln in enumerate(lines, start=1):
        inv.lines.append(PurchaseInvoiceLine(position=i, description=ln.description, item_num=ln.item_num,
                                             quantity=ln.quantity, unit_price=ln.unit_price, amount=ln.amount,
                                             po_line=ln.po_line, project=projects.get(i, "")))
    invoices.classify(db, erp, inv)
    invoices.event(inv, user.name, "lijnen aangepast", f"{len(lines)} lijn(en)")
    db.commit()
    return _detail(db, inv, user)


@router.get("")
def overview(user: User = Depends(bookkeeper), db: Session = Depends(get_db),
             status: str = Query("", max_length=20), q: str = Query("", max_length=100)):
    names = _users(db)
    every = list(db.scalars(select(PurchaseInvoice).where(
        PurchaseInvoice.status.in_(("niet_herkend", "te_keuren", "op_wacht", "goedgekeurd")))
        .order_by(PurchaseInvoice.received_at)))
    waiting: dict[str, int] = {}
    no_approver = 0
    for inv in every:
        if inv.status != "te_keuren":
            continue
        a = invoices.approver_id_of(db, inv)
        if a is None:
            no_approver += 1
            continue
        label = names.get(a, "?")
        sub = invoices.active_substitute(db, a)
        if sub:
            label += f" (vervangen door {names.get(sub.substitute_id, '?')} tot {sub.date_to.strftime('%d/%m')})"
        waiting[label] = waiting.get(label, 0) + 1
    result = None
    if status or q:
        stmt = select(PurchaseInvoice).order_by(PurchaseInvoice.received_at.desc()).limit(300)
        if status:
            stmt = stmt.where(PurchaseInvoice.status == status)
        if q.strip():
            stmt = stmt.where(invoices.search_filter(q))
        result = [_summary(db, inv, names) for inv in db.scalars(stmt)]
    return {
        "tiles": {
            "to_book": sum(1 for x in every if x.status == "goedgekeurd"),
            "to_book_amount": round(sum((x.total_excl or 0) * (-1 if x.doc_type == "creditnota" else 1)
                                        for x in every if x.status == "goedgekeurd"), 2),
            "waiting": sum(1 for x in every if x.status == "te_keuren"),
            "on_hold": sum(1 for x in every if x.status == "op_wacht"),
            "unrecognised": sum(1 for x in every if x.status == "niet_herkend"),
            "no_approver": no_approver,
        },
        "to_book": [_summary(db, x, names) for x in every if x.status == "goedgekeurd"],
        "on_hold": [_summary(db, x, names) for x in every if x.status == "op_wacht"],
        "unrecognised": [_summary(db, x, names) for x in every if x.status == "niet_herkend"],
        "waiting_per_approver": [{"approver": k, "count": v} for k, v in sorted(waiting.items())],
        "results": result,
        "mailbox": {"configured": mailbox.configured(), **mailbox.status},
    }


@router.post("/opladen")
async def upload(background: BackgroundTasks, file: UploadFile = File(...), user: User = Depends(bookkeeper),
                 db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp),
                 factory=Depends(get_session_factory), ai_factory=Depends(get_ai_factory)):
    """Een factuur manueel toevoegen: Peppol-XML of pdf."""
    content = await file.read(MAX_UPLOAD + 1)
    if len(content) > MAX_UPLOAD:
        raise HTTPException(status_code=400, detail="Bestand is te groot (max. 25 MB)")
    name = file.filename or "factuur"
    if name.lower().endswith(".xml") or looks_like_ubl(content):
        try:
            parsed = parse(content)
        except PeppolError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        inv = invoices.create(db, erp, user.name, parsed, xml=content, mail_subject=f"Opgeladen: {name}")
        if inv is None:
            raise HTTPException(status_code=409, detail="Deze factuur van deze leverancier is er al")
    elif name.lower().endswith(".pdf") or content[:5] == b"%PDF-":
        inv = invoices.create(db, erp, user.name, None, pdf=content, pdf_name=name, mail_subject=f"Opgeladen: {name}")
        inv.ai_status = "nieuw" if ai_factory is not None else "handmatig"
    else:
        raise HTTPException(status_code=400, detail="Alleen Peppol-XML of pdf")
    db.commit()
    if inv.ai_status == "nieuw" and ai_factory is not None:
        background.add_task(invoices.read_in_background, factory, get_erp, ai_factory, inv.id)
    return _detail(db, inv, user)


def _ai_editable(inv: PurchaseInvoice) -> None:
    if not inv.pdf_sha or inv.status not in ("niet_herkend", "te_keuren", "op_wacht"):
        raise HTTPException(status_code=400, detail="Deze factuur kan je niet (meer) laten lezen")


@router.post("/{invoice_id}/ai-lezen")
def ai_read(invoice_id: int, background: BackgroundTasks, user: User = Depends(bookkeeper),
            db: Session = Depends(get_db), factory=Depends(get_session_factory), ai_factory=Depends(get_ai_factory)):
    """Opnieuw laten lezen: met API-sleutel meteen, anders via Claude Desktop (handmatig)."""
    inv = _get(db, invoice_id)
    _ai_editable(inv)
    inv.ai_status, inv.ai_note = ("nieuw", "") if ai_factory is not None else ("handmatig", "")
    db.commit()
    if ai_factory is not None:
        background.add_task(invoices.read_in_background, factory, get_erp, ai_factory, inv.id)
    return _detail(db, inv, user)


@router.get("/{invoice_id}/ai-opdracht")
def ai_prompt(invoice_id: int, user: User = Depends(bookkeeper), db: Session = Depends(get_db)):
    inv = _get(db, invoice_id)
    _ai_editable(inv)
    return {"prompt": manual_invoice_prompt(inv.pdf_name or "factuur.pdf")}


class ManualIn(BaseModel):
    text: str = Field(min_length=2, max_length=2_000_000)


@router.post("/{invoice_id}/ai-antwoord")
def ai_answer(invoice_id: int, body: ManualIn, user: User = Depends(bookkeeper), db: Session = Depends(get_db),
              erp: ErpSource = Depends(get_erp)):
    """Het antwoord van Claude Desktop plakken."""
    inv = _get(db, invoice_id)
    _ai_editable(inv)
    try:
        ex = parse_manual(body.text, InvoiceExtraction)
    except AiError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    invoices.apply_extraction(db, erp, inv, ex, user.name)
    db.commit()
    return _detail(db, inv, user)


@router.post("/{invoice_id}/bevestigen")
def confirm(invoice_id: int, user: User = Depends(bookkeeper), db: Session = Depends(get_db)):
    """De inboeker heeft de gelezen gegevens nagekeken: naar de goedkeurder."""
    inv = _get(db, invoice_id)
    if inv.status != "niet_herkend":
        raise HTTPException(status_code=400, detail="Deze factuur staat al bij de goedkeurder")
    if not inv.supplier_num:
        raise HTTPException(status_code=400, detail="Kies eerst de leverancier uit Adequat")
    inv.status = "te_keuren"
    invoices.event(inv, user.name, "bevestigd", "gegevens nagekeken")
    db.commit()
    return _detail(db, inv, user)


@router.post("/mailbox/ophalen")
def fetch_now(user: User = Depends(bookkeeper), db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)):
    try:
        return {"result": mailbox.fetch(db, erp)}
    except mailbox.MailboxError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


# ---------- instellingen per leverancier ----------


@router.get("/instellingen/leveranciers")
def supplier_settings(user: User = Depends(bookkeeper), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(InvoiceSupplier).order_by(InvoiceSupplier.supplier_name)))
    names = _users(db)
    configured = {r.supplier_num for r in rows}
    # Leveranciers met facturen maar zonder instelling: die moeten nog een goedkeurder krijgen.
    missing = db.execute(select(PurchaseInvoice.supplier_num, func.max(PurchaseInvoice.supplier_name))
                         .where(PurchaseInvoice.supplier_num != "", PurchaseInvoice.status.in_(invoices.OPEN_FOR_APPROVER))
                         .group_by(PurchaseInvoice.supplier_num)).all()
    return {
        "suppliers": [{"supplier_num": r.supplier_num, "supplier_name": r.supplier_name, "kind": r.kind,
                       "approver_id": r.approver_id, "approver": names.get(r.approver_id) if r.approver_id else None,
                       "booker_id": r.booker_id, "booker": names.get(r.booker_id) if r.booker_id else None}
                      for r in rows],
        "without_setting": [{"supplier_num": n, "supplier_name": name} for n, name in missing if n not in configured],
    }


class SupplierSettingIn(BaseModel):
    supplier_name: str = Field("", max_length=255)
    kind: str = Field("auto", pattern="^(auto|goederen|diensten)$")
    approver_id: int | None = None
    booker_id: int | None = None


@router.put("/instellingen/leveranciers/{supplier_num}")
def save_supplier_setting(supplier_num: str, body: SupplierSettingIn, user: User = Depends(bookkeeper),
                          db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)):
    for uid in (body.approver_id, body.booker_id):
        if uid is not None and db.get(User, uid) is None:
            raise HTTPException(status_code=400, detail="Onbekende gebruiker")
    row = invoices.setting_for(db, supplier_num) or InvoiceSupplier(supplier_num=supplier_num.strip())
    old_kind = row.kind
    row.supplier_name, row.kind = body.supplier_name.strip(), body.kind
    row.approver_id, row.booker_id = body.approver_id, body.booker_id
    row.updated_by, row.updated_at = user.name, invoices.now()
    db.add(row)
    db.flush()
    if old_kind != body.kind:  # open facturen opnieuw indelen
        for inv in db.scalars(select(PurchaseInvoice).where(
                PurchaseInvoice.supplier_num == row.supplier_num,
                PurchaseInvoice.status.in_(("niet_herkend", "te_keuren", "op_wacht")))):
            invoices.classify(db, erp, inv)
    db.commit()
    return {"ok": True}


@router.delete("/instellingen/leveranciers/{supplier_num}")
def delete_supplier_setting(supplier_num: str, user: User = Depends(bookkeeper), db: Session = Depends(get_db)):
    row = invoices.setting_for(db, supplier_num)
    if row:
        db.delete(row)
        db.commit()
    return {"ok": True}


@router.get("/instellingen/erp-leveranciers")
def erp_suppliers(q: str = Query("", max_length=100), user: User = Depends(bookkeeper),
                  erp: ErpSource = Depends(get_erp)):
    try:
        return [s.model_dump() for s in erp.search_suppliers(q, 30)]
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/instellingen/gebruikers")
def users(user: User = Depends(member), db: Session = Depends(get_db)):
    return [{"id": u.id, "name": u.name} for u in db.scalars(select(User).where(User.is_active.is_(True))
                                                              .order_by(User.name))]


# ---------- vervanging tijdens verlof ----------


class SubstituteIn(BaseModel):
    approver_id: int
    substitute_id: int
    date_from: date
    date_to: date


@router.get("/instellingen/vervanging")
def substitutes(user: User = Depends(member), db: Session = Depends(get_db)):
    names = _users(db)
    stmt = select(InvoiceSubstitute).where(InvoiceSubstitute.date_to >= date.today()).order_by(InvoiceSubstitute.date_from)
    if not _is_booker(db, user):
        stmt = stmt.where((InvoiceSubstitute.approver_id == user.id) | (InvoiceSubstitute.substitute_id == user.id))
    today = date.today()
    return [{"id": s.id, "approver_id": s.approver_id, "approver": names.get(s.approver_id),
             "substitute_id": s.substitute_id, "substitute": names.get(s.substitute_id), "date_from": s.date_from,
             "date_to": s.date_to, "created_by": s.created_by, "active": s.date_from <= today <= s.date_to,
             "can_edit": _is_booker(db, user) or s.approver_id == user.id}
            for s in db.scalars(stmt)]


@router.post("/instellingen/vervanging")
def add_substitute(body: SubstituteIn, user: User = Depends(member), db: Session = Depends(get_db)):
    if body.approver_id != user.id and not _is_booker(db, user):
        raise HTTPException(status_code=403, detail="Je kan alleen je eigen vervanger kiezen")
    if body.approver_id == body.substitute_id:
        raise HTTPException(status_code=400, detail="De vervanger moet iemand anders zijn")
    if body.date_to < body.date_from:
        raise HTTPException(status_code=400, detail="De einddatum ligt voor de begindatum")
    if db.get(User, body.approver_id) is None or db.get(User, body.substitute_id) is None:
        raise HTTPException(status_code=400, detail="Onbekende gebruiker")
    row = InvoiceSubstitute(approver_id=body.approver_id, substitute_id=body.substitute_id, date_from=body.date_from,
                            date_to=body.date_to, created_by=user.name)
    db.add(row)
    db.commit()
    return {"id": row.id}


@router.delete("/instellingen/vervanging/{substitute_id}")
def delete_substitute(substitute_id: int, user: User = Depends(member), db: Session = Depends(get_db)):
    row = db.get(InvoiceSubstitute, substitute_id)
    if row is None:
        return {"ok": True}
    if row.approver_id != user.id and not _is_booker(db, user):
        raise HTTPException(status_code=403, detail="Je kan alleen je eigen vervanging aanpassen")
    if row.date_from <= date.today():  # al begonnen: stoppen op gisteren i.p.v. wissen, zodat het logboek klopt
        from datetime import timedelta

        row.date_to = date.today() - timedelta(days=1)
        if row.date_to < row.date_from:
            db.delete(row)
    else:
        db.delete(row)
    db.commit()
    return {"ok": True}
