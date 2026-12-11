import hashlib
import json
import os
import re
import threading
from datetime import date, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..archive import (DEPARTMENTS, DOC_TYPES, LINK_KINDS, ArchiveError, add_version, audit, check_name, key_from_name,
                       new_document, read, suggest_key)
from ..config import get_settings
from ..db import get_db, get_session_factory
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..features import departments_of, effective, require_feature
from ..models import ArchiveDoc, ArchiveLink, ArchiveVersion, AuditLog, User
from ..security import require_admin
from .templates import download_response

router = APIRouter(prefix="/api/archive", tags=["archive"])
member = require_feature("archief")


class LinkIn(BaseModel):
    kind: str
    key: str = Field(min_length=1, max_length=100)
    label: str = Field("", max_length=255)


class VersionOut(BaseModel):
    id: int
    version: int
    filename: str
    media_type: str
    size: int
    uploaded_by: str
    created_at: datetime
    has_text: bool


class DocOut(BaseModel):
    id: int
    title: str
    doc_type: str
    department: str
    note: str
    source_path: str
    retention_until: date | None
    created_by: str
    created_at: datetime
    updated_at: datetime
    links: list[LinkIn]
    latest: VersionOut


class AuditOut(BaseModel):
    user: str
    action: str
    detail: str
    at: datetime


class DocDetail(DocOut):
    versions: list[VersionOut]
    log: list[AuditOut]


class DocUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=500)
    doc_type: str | None = None
    department: str | None = None
    note: str | None = Field(None, max_length=5000)
    retention_until: date | None = None


def _version(v: ArchiveVersion) -> VersionOut:
    return VersionOut(id=v.id, version=v.version, filename=v.filename, media_type=v.media_type, size=v.size,
                      uploaded_by=v.uploaded_by, created_at=v.created_at, has_text=bool(v.text))


def _out(d: ArchiveDoc) -> DocOut:
    return DocOut(
        id=d.id, title=d.title, doc_type=d.doc_type, department=d.department, note=d.note,
        source_path=d.source_path, retention_until=d.retention_until, created_by=d.created_by,
        created_at=d.created_at, updated_at=d.updated_at,
        links=[LinkIn(kind=link.kind, key=link.key, label=link.label) for link in d.links],
        latest=_version(d.versions[0]),
    )


def _detail(db: Session, d: ArchiveDoc) -> DocDetail:
    log = db.scalars(select(AuditLog).where(AuditLog.doc_id == d.id).order_by(AuditLog.at.desc()).limit(50))
    return DocDetail(**_out(d).model_dump(), versions=[_version(v) for v in d.versions],
                     log=[AuditOut(user=a.user, action=a.action, detail=a.detail, at=a.at) for a in log])


def visible_departments(db: Session, user: User) -> set[str] | None:
    """None = alles (beheerder). Anders: documenten zonder afdeling + die van de eigen afdelingen."""
    if user.is_admin:
        return None
    return departments_of(effective(db, user))


def _check_department(db: Session, user: User, department: str) -> None:
    allowed = visible_departments(db, user)
    if department and allowed is not None and department not in allowed:
        raise HTTPException(status_code=403, detail="Je hoort niet bij die afdeling")


def _get(db: Session, doc_id: int, user: User) -> ArchiveDoc:
    d = db.get(ArchiveDoc, doc_id)
    allowed = visible_departments(db, user)
    if d is None or d.deleted or (d.department and allowed is not None and d.department not in allowed):
        raise HTTPException(status_code=404, detail="Document niet gevonden")
    return d


def _links(raw: str) -> list[LinkIn]:
    try:
        items = [LinkIn.model_validate(x) for x in json.loads(raw or "[]")]
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="Ongeldige koppelingen") from exc
    for link in items:
        if link.kind not in LINK_KINDS:
            raise HTTPException(status_code=400, detail=f"Onbekende koppeling {link.kind}")
    return items


def _set_links(d: ArchiveDoc, links: list[LinkIn]) -> None:
    wanted = {(link.kind, link.key.strip()): link for link in links}
    d.links[:] = [x for x in d.links if (x.kind, x.key) in wanted]
    have = {(x.kind, x.key) for x in d.links}
    for (kind, key), link in wanted.items():
        if (kind, key) not in have:
            d.links.append(ArchiveLink(kind=kind, key=key, label=link.label))


def known_numbers(kind: str, erp: ErpSource) -> dict[str, str] | None:
    """Gekende artikelnummers (HOOFDLETTERS -> zoals in het ERP) om bestandsnamen aan te toetsen.
    Voor andere koppelingen, of als het ERP niet bereikbaar is: None (de naam zelf wordt het nummer)."""
    if kind != "artikel":
        return None
    from .dashboard import erp_index

    try:
        _, index, _ = erp_index(erp)
    except ErpError:
        return None
    return {re.sub(r"\s+", "", num).upper(): num.strip() for num, _ in index if num and num.strip()}


class SameNameIn(BaseModel):
    names: list[str] = Field(max_length=5000)


@router.post("/same-name")
def same_name(data: SameNameIn, db: Session = Depends(get_db), user: User = Depends(member)):
    """Documenten waarvan de laatste versie dezelfde bestandsnaam heeft (hoofdletters tellen niet),
    zodat de gebruiker kan kiezen: nieuwe versie of apart document."""
    wanted = {n.strip().lower(): n for n in data.names if n.strip()}
    if not wanted:
        return {}
    latest = (select(ArchiveVersion.doc_id, func.max(ArchiveVersion.version).label("v"))
              .group_by(ArchiveVersion.doc_id).subquery())
    query = (select(ArchiveDoc, ArchiveVersion)
             .join(latest, latest.c.doc_id == ArchiveDoc.id)
             .join(ArchiveVersion, (ArchiveVersion.doc_id == ArchiveDoc.id) & (ArchiveVersion.version == latest.c.v))
             .where(ArchiveDoc.deleted.is_(False), func.lower(ArchiveVersion.filename).in_(list(wanted)))
             .order_by(ArchiveDoc.updated_at.desc()))
    allowed = visible_departments(db, user)
    if allowed is not None:
        query = query.where(ArchiveDoc.department.in_(["", *sorted(allowed)]))
    out: dict[str, list[dict]] = {}
    for d, v in db.execute(query).all():
        hits = out.setdefault(wanted[v.filename.lower()], [])
        if len(hits) < 5:
            hits.append({"id": d.id, "title": d.title, "doc_type": d.doc_type, "version": v.version,
                         "links": [f"{x.kind} {x.key}" for x in d.links]})
    return out


class MatchIn(BaseModel):
    kind: str
    names: list[str] = Field(max_length=5000)


@router.post("/match-names")
def match_names(data: MatchIn, user: User = Depends(member), erp: ErpSource = Depends(get_erp)):
    """Welk nummer hoort bij elke bestandsnaam? None = geen gekend artikel (de gebruiker beslist)."""
    if data.kind not in LINK_KINDS:
        raise HTTPException(status_code=400, detail="Onbekende koppeling")
    known = known_numbers(data.kind, erp)
    keys = {n: key_from_name(n, known) for n in data.names}
    suggestions = {n: suggest_key(n, known) for n, k in keys.items() if k is None and known is not None}
    return {"checked": known is not None, "keys": keys, "suggestions": suggestions}


async def _read(file: UploadFile) -> tuple[str, bytes]:
    name = (file.filename or "bestand").replace("\\", "/").rsplit("/", 1)[-1]
    limit = get_settings().archive_max_mb * 1024 * 1024
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(status_code=400, detail=f"{name} is groter dan {get_settings().archive_max_mb} MB")
    if not content:
        raise HTTPException(status_code=400, detail=f"{name} is leeg")
    try:
        check_name(name)
    except ArchiveError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return name, content


@router.get("/meta")
def meta(user: User = Depends(member)):
    return {"doc_types": DOC_TYPES, "departments": DEPARTMENTS, "link_kinds": LINK_KINDS}


@router.get("/docs")
def search(
    q: str = Query("", max_length=200),
    doc_type: str = "",
    department: str = "",
    kind: str = "",
    key: str = Query("", max_length=100),
    since: date | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(member),
):
    """Zoeken in titel, bestandsnaam, gelezen tekst en koppelingen."""
    latest = (select(ArchiveVersion.doc_id, func.max(ArchiveVersion.version).label("v"))
              .group_by(ArchiveVersion.doc_id).subquery())
    query = (select(ArchiveDoc)
             .join(latest, latest.c.doc_id == ArchiveDoc.id)
             .join(ArchiveVersion, (ArchiveVersion.doc_id == ArchiveDoc.id) & (ArchiveVersion.version == latest.c.v))
             .where(ArchiveDoc.deleted.is_(False)))
    for word in q.split()[:8]:
        like = f"%{word}%"
        linked = select(ArchiveLink.doc_id).where(or_(ArchiveLink.key.ilike(like), ArchiveLink.label.ilike(like)))
        query = query.where(or_(ArchiveDoc.title.ilike(like), ArchiveVersion.filename.ilike(like),
                                ArchiveVersion.text.ilike(like), ArchiveDoc.note.ilike(like),
                                ArchiveDoc.id.in_(linked)))
    allowed = visible_departments(db, user)
    if allowed is not None:
        query = query.where(ArchiveDoc.department.in_(["", *sorted(allowed)]))
    if doc_type:
        query = query.where(ArchiveDoc.doc_type == doc_type)
    if department:
        query = query.where(ArchiveDoc.department == department)
    if kind:
        linked = select(ArchiveLink.doc_id).where(ArchiveLink.kind == kind)
        if key:
            linked = linked.where(ArchiveLink.key == key.strip())
        query = query.where(ArchiveDoc.id.in_(linked))
    if since:
        query = query.where(ArchiveDoc.created_at >= datetime.combine(since, datetime.min.time()))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    docs = db.scalars(query.options(selectinload(ArchiveDoc.links), selectinload(ArchiveDoc.versions))
                      .order_by(ArchiveDoc.created_at.desc(), ArchiveDoc.id.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "items": [_out(d) for d in docs]}


@router.post("/docs", response_model=list[DocOut], status_code=status.HTTP_201_CREATED)
async def upload(
    files: list[UploadFile] = File(...),
    doc_type: str = Form(...),
    department: str = Form(""),
    links: str = Form("[]"),
    link_from_name: str = Form(""),
    name_keys: str = Form("{}"),
    db: Session = Depends(get_db),
    user: User = Depends(member),
    erp: ErpSource = Depends(get_erp),
):
    """Elk bestand wordt een document met dezelfde soort, afdeling en koppelingen.
    link_from_name (bv. artikel): koppel ook aan het nummer in de bestandsnaam zonder extensie."""
    if len(files) > 100:
        raise HTTPException(status_code=400, detail="Maximaal 100 bestanden per keer")
    wanted = _links(links)
    if link_from_name and link_from_name not in LINK_KINDS:
        raise HTTPException(status_code=400, detail=f"Onbekende koppeling {link_from_name}")
    known = known_numbers(link_from_name, erp) if link_from_name else None
    try:
        chosen = {str(k): str(v).strip()[:100] for k, v in json.loads(name_keys or "{}").items() if str(v).strip()}
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=400, detail="Ongeldige keuze van nummers") from exc
    _check_department(db, user, department)
    read_files = [await _read(f) for f in files]
    docs = []
    try:
        for name, content in read_files:
            d = new_document(db, name, content, user.name, doc_type, department)
            own = list(wanted)
            key = (key_from_name(name, known) or chosen.get(name)) if link_from_name else None
            if key:
                own.append(LinkIn(kind=link_from_name, key=key))
            _set_links(d, own)
            docs.append(d)
    except ArchiveError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    db.commit()
    return [_out(d) for d in docs]


@router.get("/docs/{doc_id}", response_model=DocDetail)
def detail(doc_id: int, db: Session = Depends(get_db), user: User = Depends(member)):
    return _detail(db, _get(db, doc_id, user))


@router.patch("/docs/{doc_id}", response_model=DocDetail)
def update(doc_id: int, body: DocUpdate, db: Session = Depends(get_db), user: User = Depends(member)):
    d = _get(db, doc_id, user)
    data = body.model_dump(exclude_unset=True)
    if "doc_type" in data and data["doc_type"] not in DOC_TYPES:
        raise HTTPException(status_code=400, detail="Onbekende soort")
    if data.get("department") and data["department"] not in DEPARTMENTS:
        raise HTTPException(status_code=400, detail="Onbekende afdeling")
    if "department" in data:
        _check_department(db, user, data["department"])
    changes = []
    for k, v in data.items():
        if getattr(d, k) != v:
            changes.append(f"{k}: {getattr(d, k) or '–'} → {v or '–'}")
            setattr(d, k, v)
    if changes:
        audit(db, user.name, "gewijzigd", d.id, "; ".join(changes))
    db.commit()
    return _detail(db, d)


@router.put("/docs/{doc_id}/links", response_model=DocDetail)
def set_links(doc_id: int, links: list[LinkIn], db: Session = Depends(get_db), user: User = Depends(member)):
    d = _get(db, doc_id, user)
    for link in links:
        if link.kind not in LINK_KINDS:
            raise HTTPException(status_code=400, detail=f"Onbekende koppeling {link.kind}")
    _set_links(d, links)
    audit(db, user.name, "koppelingen", d.id, ", ".join(f"{x.kind} {x.key}" for x in links) or "geen")
    db.commit()
    return _detail(db, d)


@router.post("/docs/{doc_id}/versions", response_model=DocDetail, status_code=status.HTTP_201_CREATED)
async def new_version(doc_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                      user: User = Depends(member)):
    d = _get(db, doc_id, user)
    name, content = await _read(file)
    if d.versions and d.versions[0].sha256 == hashlib.sha256(content).hexdigest():
        # Exact hetzelfde bestand als de laatste versie: geen nieuwe versie.
        return _detail(db, d)
    v = add_version(db, d, name, content, user.name)
    audit(db, user.name, "nieuwe versie", d.id, f"versie {v.version}: {name}")
    db.commit()
    return _detail(db, d)


@router.get("/docs/{doc_id}/versions/{version_id}/file")
def download(doc_id: int, version_id: int, inline: bool = False, db: Session = Depends(get_db),
             user: User = Depends(member)):
    d = _get(db, doc_id, user)
    v = next((x for x in d.versions if x.id == version_id), None)
    if v is None:
        raise HTTPException(status_code=404, detail="Versie niet gevonden")
    try:
        content = read(v.sha256)
    except ArchiveError as exc:
        raise HTTPException(status_code=410, detail=str(exc))
    audit(db, user.name, "geopend" if inline else "gedownload", d.id, f"versie {v.version}")
    db.commit()
    return download_response(content, v.filename, inline=inline, media_type=v.media_type)


@router.delete("/docs/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(doc_id: int, db: Session = Depends(get_db), user: User = Depends(member)):
    """Verdwijnt uit het archief; het bestand en het logboek blijven bewaard (terug te zetten door IT)."""
    d = _get(db, doc_id, user)
    d.deleted = True
    audit(db, user.name, "verwijderd", d.id, d.title)
    db.commit()


# --- Netwerkmap overzetten (enkel beheerders) --------------------------------------------------
# De dienst DocApp leest de map zelf, dus het pad moet bereikbaar zijn voor de account van de
# dienst (bv. \\server\share\CMR). Het overzetten loopt op de achtergrond; één tegelijk.

class FolderImportIn(BaseModel):
    folder: str = Field(min_length=1, max_length=1000)
    doc_type: str
    department: str = ""
    link_kind: str = ""
    link_from: str = "map"
    name_keys: dict[str, str] = {}  # bestandsnaam -> nummer, gekozen door de gebruiker na een proef
    dry_run: bool = True


class FolderImportStatus(BaseModel):
    running: bool = False
    folder: str = ""
    dry_run: bool = False
    started_by: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None
    progress: str = ""
    new: int = 0
    versions: int = 0
    unchanged: int = 0
    skipped: list[str] = []
    unlinked: list[dict] = []  # {"file": pad, "suggestion": nummer of None}
    errors: list[str] = []
    failed: str = ""


_import_lock = threading.Lock()
_import_state = FolderImportStatus()


def _run_import(factory, data: FolderImportIn, erp: ErpSource) -> None:
    global _import_state
    from ..archive_import import import_folder

    def log(line: str) -> None:
        _import_state.progress = line.strip()

    try:
        known = None
        if data.link_kind and data.link_from == "naam":
            log("Artikelnummers uit het ERP lezen…")
            known = known_numbers(data.link_kind, erp)
        r = import_folder(factory, data.folder, data.doc_type, data.department, data.link_kind,
                          dry_run=data.dry_run, log=log, link_from=data.link_from, known=known,
                          name_keys=data.name_keys)
        _import_state = _import_state.model_copy(update=dict(
            new=r.new, versions=r.versions, unchanged=r.unchanged, skipped=r.skipped[:200],
            unlinked=[{"file": f, "suggestion": suggest_key(f, known) if known else None} for f in r.unlinked[:500]], errors=r.errors[:200]))
    except Exception as exc:  # noqa: BLE001 - de fout moet in het scherm komen, niet in het log verdwijnen
        _import_state.failed = str(exc)
    finally:
        _import_state.running = False
        _import_state.finished_at = datetime.now()


@router.post("/import-folder", response_model=FolderImportStatus, status_code=status.HTTP_202_ACCEPTED)
def import_folder_start(data: FolderImportIn, user: User = Depends(require_admin),
                        factory=Depends(get_session_factory), erp: ErpSource = Depends(get_erp)):
    global _import_state
    if data.doc_type not in DOC_TYPES:
        raise HTTPException(status_code=400, detail="Kies een soort document")
    if data.department and data.department not in DEPARTMENTS:
        raise HTTPException(status_code=400, detail="Onbekende afdeling")
    if data.link_kind and data.link_kind not in LINK_KINDS:
        raise HTTPException(status_code=400, detail="Onbekende koppeling")
    if data.link_from not in ("map", "naam"):
        raise HTTPException(status_code=400, detail="Koppel via de submap of via de bestandsnaam")
    folder = data.folder.strip().strip('"')
    if not os.path.isdir(folder):
        raise HTTPException(status_code=400, detail=f"De server vindt de map {folder} niet, of de dienst DocApp "
                                                    "mag ze niet lezen")
    with _import_lock:
        if _import_state.running:
            raise HTTPException(status_code=409, detail="Er loopt al een overzetting")
        data.folder = folder
        _import_state = FolderImportStatus(running=True, folder=folder, dry_run=data.dry_run, started_by=user.name,
                                           started_at=datetime.now(), progress="Bezig met lezen…")
    threading.Thread(target=_run_import, args=(factory, data, erp), daemon=True).start()
    return _import_state


@router.get("/import-folder", response_model=FolderImportStatus)
def import_folder_status(user: User = Depends(require_admin)):
    return _import_state
