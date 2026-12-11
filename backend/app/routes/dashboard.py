"""Dashboard: tegels per functie; enkel de functies die voor de gebruiker aan staan.

Daarnaast het eigen dashboard: welke tegels een gebruiker gekozen heeft en in welke volgorde.
"""

import json
import threading
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analysis import regulation_state
from ..db import get_db
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..features import effective, require_feature
from ..models import Dossier, DossierItem, Question, Regulation, SupplierDoc, User, UserDashboard
from ..security import get_current_user

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

INDEX_TTL = 15 * 60
_cache: dict[str, tuple[float, list[tuple[str, str]], dict[str, str]]] = {}
_lock = threading.Lock()


def erp_index(erp: ErpSource, refresh: bool = False) -> tuple[float, list[tuple[str, str]], dict[str, str]]:
    """Alle artikels met hun groep, 15 minuten bewaard (het ERP lezen duurt even)."""
    with _lock:
        hit = _cache.get(erp.name)
        if hit and not refresh and time.time() - hit[0] < INDEX_TTL:
            return hit
        index = erp.article_index()
        try:
            names = erp.group_names()
        except ErpError:
            names = {}
        _cache[erp.name] = (time.time(), index, names)
        return _cache[erp.name]


def items_with_doc(db: Session) -> set[str]:
    """Artikels in een (niet gearchiveerd) dossier dat een leveranciers-DoC heeft."""
    has_doc = select(SupplierDoc.dossier_id)
    rows = db.scalars(
        select(DossierItem.item_num)
        .join(Dossier, Dossier.id == DossierItem.dossier_id)
        .where(Dossier.archived.is_(False), Dossier.id.in_(has_doc))
    )
    return set(rows)


def _without_doc(db: Session, erp: ErpSource, refresh: bool) -> dict:
    loaded, index, names = erp_index(erp, refresh)
    covered = items_with_doc(db)
    groups: dict[str, dict] = {}
    for item_num, group in index:
        g = groups.setdefault(group, {"code": group, "name": names.get(group, ""), "total": 0, "without": 0})
        g["total"] += 1
        if item_num not in covered:
            g["without"] += 1
    rows = sorted(groups.values(), key=lambda g: (-g["without"], g["code"]))
    return {
        "total": len(index),
        "without": sum(g["without"] for g in rows),
        "groups": rows,
        "loaded_at": datetime.fromtimestamp(loaded, timezone.utc).isoformat(),
    }


@router.get("")
def dashboard(
    refresh: bool = False,
    db: Session = Depends(get_db),
    erp: ErpSource = Depends(get_erp),
    user: User = Depends(get_current_user),
):
    """Kerncijfers voor het eigen dashboard en het afdelingsdashboard Kwaliteit; elk cijfer enkel
    als de functie erachter aan staat."""
    allowed = effective(db, user)
    tiles: dict = {}
    if allowed["zonder_doc"]:
        try:
            tiles["zonder_doc"] = _without_doc(db, erp, refresh)
        except ErpError as exc:
            tiles["zonder_doc"] = {"error": str(exc)}
    if allowed["dossiers"]:
        open_q = db.scalars(
            select(SupplierDoc.dossier_id).join(Question, Question.doc_id == SupplierDoc.id).where(Question.answer == "")
        ).all()
        tiles["vragen"] = {"open": len(open_q), "dossiers": len(set(open_q))}
    if allowed["regelgeving"]:
        regs = db.scalars(select(Regulation).where(Regulation.archived.is_(False))).all()
        transition = [r for r in regs if regulation_state(r) == "In overgang"]
        tiles["regelgeving"] = {
            "in_overgang": len(transition),
            "namen": [r.reference or r.name for r in transition][:3],
        }
    return tiles


@router.get("/zonder-doc")
def without_doc_items(
    group: str = Query("", max_length=20),
    limit: int = Query(500, ge=1, le=5000),
    db: Session = Depends(get_db),
    erp: ErpSource = Depends(get_erp),
    user: User = Depends(require_feature("zonder_doc")),
):
    """De artikels zonder DoC in één artikelgroep."""
    try:
        _, index, names = erp_index(erp)
        covered = items_with_doc(db)
        nums = sorted(n for n, g in index if g == group and n not in covered)
        descriptions = erp.describe_items(nums[:limit]) if nums else {}
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {
        "group": group,
        "name": names.get(group, ""),
        "total": len(nums),
        "items": [{"item_num": n, "description": descriptions.get(n, "")} for n in nums[:limit]],
    }


class LayoutIn(BaseModel):
    layout: list[str] = Field(max_length=60)


@router.get("/mijn")
def my_layout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """De tegels van mijn dashboard; null = nog niets gekozen (de app toont dan de standaardtegels)."""
    row = db.get(UserDashboard, user.id)
    if row is None:
        return {"layout": None}
    try:
        layout = [str(x) for x in json.loads(row.layout or "[]")]
    except ValueError:
        layout = []
    return {"layout": layout}


@router.put("/mijn")
def save_layout(data: LayoutIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    layout: list[str] = []
    for key in data.layout:
        key = key.strip()[:40]
        if key and key not in layout:
            layout.append(key)
    row = db.get(UserDashboard, user.id)
    if row is None:
        db.add(UserDashboard(user_id=user.id, layout=json.dumps(layout)))
    else:
        row.layout = json.dumps(layout)
    db.commit()
    return {"layout": layout}
