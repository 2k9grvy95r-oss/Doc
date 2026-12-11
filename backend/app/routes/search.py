"""Snelzoeken (Ctrl+K): één zoekveld over artikels, documenten, facturen en dossiers.

Elke groep verschijnt enkel als de gebruiker die module mag gebruiken, en binnen een groep
enkel de records die hij ook op het eigen scherm zou zien.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import invoices
from ..db import get_db
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..features import effective
from ..models import ArchiveDoc, ArchiveLink, ArchiveVersion, Dossier, InvoiceSupplier, PurchaseInvoice, User
from ..security import get_current_user
from .archive import visible_departments

router = APIRouter(prefix="/api/zoeken", tags=["zoeken"])
PER_GROUP = 6


def _articles(erp: ErpSource, q: str) -> tuple[list[dict], str]:
    try:
        rows = erp.search_articles(q, PER_GROUP)
    except ErpError as exc:
        return [], f"Artikels: {exc}"
    return [{"id": a.item_num, "title": f"{a.item_num} · {a.description}".strip(" ·"), "sub": "Artikel"}
            for a in rows], ""


def _documents(db: Session, user: User, q: str) -> list[dict]:
    latest = (select(ArchiveVersion.doc_id, func.max(ArchiveVersion.version).label("v"))
              .group_by(ArchiveVersion.doc_id).subquery())
    query = (select(ArchiveDoc, ArchiveVersion.filename)
             .join(latest, latest.c.doc_id == ArchiveDoc.id)
             .join(ArchiveVersion, (ArchiveVersion.doc_id == ArchiveDoc.id) & (ArchiveVersion.version == latest.c.v))
             .where(ArchiveDoc.deleted.is_(False)))
    for word in q.split()[:6]:
        like = f"%{word}%"
        linked = select(ArchiveLink.doc_id).where(or_(ArchiveLink.key.ilike(like), ArchiveLink.label.ilike(like)))
        query = query.where(or_(ArchiveDoc.title.ilike(like), ArchiveVersion.filename.ilike(like),
                                ArchiveDoc.id.in_(linked)))
    allowed = visible_departments(db, user)
    if allowed is not None:
        query = query.where(ArchiveDoc.department.in_(["", *sorted(allowed)]))
    rows = db.execute(query.order_by(ArchiveDoc.updated_at.desc()).limit(PER_GROUP)).all()
    return [{"id": d.id, "title": d.title or name, "sub": f"{d.doc_type} · {name}"} for d, name in rows]


def _invoices(db: Session, user: User, q: str, booker: bool) -> list[dict]:
    query = select(PurchaseInvoice).where(invoices.search_filter(q))
    if not (booker or user.is_admin):
        # Zelfde regel als op het factuurscherm: facturen van mijn leveranciers (of van wie ik
        # vandaag vervang) en facturen die ik zelf goedkeurde of op wacht zette.
        nums = select(InvoiceSupplier.supplier_num).where(
            InvoiceSupplier.approver_id.in_(invoices.approvers_for(db, user)))
        query = query.where(or_(PurchaseInvoice.supplier_num.in_(nums), PurchaseInvoice.approved_by == user.name,
                                PurchaseInvoice.hold_by == user.name))
    rows = db.scalars(query.order_by(PurchaseInvoice.received_at.desc()).limit(PER_GROUP)).all()
    return [{"id": inv.id, "title": f"{inv.supplier_name or inv.supplier_num} · {inv.invoice_number or 'zonder nummer'}",
             "sub": f"Factuur · {inv.status.replace('_', ' ')}"} for inv in rows]


def _dossiers(db: Session, q: str) -> list[dict]:
    like = f"%{q}%"
    rows = db.scalars(select(Dossier).where(or_(Dossier.name.ilike(like), Dossier.supplier_name.ilike(like),
                                                Dossier.supplier_num == q))
                      .order_by(Dossier.archived, Dossier.supplier_name).limit(PER_GROUP)).all()
    return [{"id": d.id, "title": f"{d.supplier_name} · {d.name}", "sub": "Dossier (gearchiveerd)" if d.archived else "Dossier"}
            for d in rows]


@router.get("")
def quick_search(q: str = Query("", max_length=100), user: User = Depends(get_current_user),
                 db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)):
    q = q.strip()
    if len(q) < 2:
        return {"groups": [], "warnings": []}
    allowed = effective(db, user)
    groups: list[dict] = []
    warnings: list[str] = []
    if allowed.get("archief") or allowed.get("dossiers"):
        items, warning = _articles(erp, q)
        groups.append({"kind": "artikel", "label": "Artikels", "items": items})
        if warning:
            warnings.append(warning)
    if allowed.get("archief"):
        groups.append({"kind": "document", "label": "Documenten", "items": _documents(db, user, q)})
    booker = bool(allowed.get("afd_boekhouding"))
    if allowed.get("facturen") or booker:
        groups.append({"kind": "factuur", "label": "Facturen", "items": _invoices(db, user, q, booker)})
    if allowed.get("dossiers"):
        groups.append({"kind": "dossier", "label": "Dossiers", "items": _dossiers(db, q)})
    return {"groups": [g for g in groups if g["items"]], "warnings": warnings}
