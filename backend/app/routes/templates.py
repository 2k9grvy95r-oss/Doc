import json
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..docgen import LANGUAGES, TemplateInvalid, build_context, check_template
from ..template_design import FIELD_GROUPS, FIELDS, Design, DesignInvalid, build_docx, parse_design, unknown_fields
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..models import DocTemplate, TemplateSet, User
from ..features import require_feature
from ..security import get_current_user

router = APIRouter(prefix="/api/templates", tags=["templates"], dependencies=[Depends(require_feature("sjablonen", "dossiers"))])

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAX_BYTES = 15 * 1024 * 1024


class TemplateOut(BaseModel):
    id: int
    language: str
    filename: str
    uploaded_by: str
    created_at: datetime
    fields: list[str] = []
    unknown: list[str] = []


class TemplateSetOut(BaseModel):
    id: int
    name: str
    is_default: bool
    has_design: bool
    updated_by: str
    updated_at: datetime
    files: list[TemplateOut]  # het Word-bestand dat per taal in gebruik is


class TemplateSetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    copy_from: int | None = None


class TemplateSetUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    is_default: bool | None = None


MAX_DESIGN = 20 * 1024 * 1024


def default_set(db: Session) -> TemplateSet | None:
    return db.scalars(select(TemplateSet).order_by(TemplateSet.is_default.desc(), TemplateSet.id).limit(1)).first()


def current_template(db: Session, language: str, set_id: int | None = None) -> DocTemplate | None:
    """Het Word-bestand van deze taal in het gekozen sjabloon (of het standaardsjabloon)."""
    if set_id is None:
        t_set = default_set(db)
        set_id = t_set.id if t_set else None
    query = select(DocTemplate).where(DocTemplate.language == language)
    if set_id is not None:
        query = query.where(DocTemplate.template_set_id == set_id)
    return db.scalars(query.order_by(DocTemplate.id.desc()).limit(1)).first()


def _out(t: DocTemplate) -> TemplateOut:
    try:
        check = check_template(t.content)
    except TemplateInvalid:
        check = {"fields": [], "unknown": []}
    return TemplateOut(id=t.id, language=t.language, filename=t.filename, uploaded_by=t.uploaded_by,
                       created_at=t.created_at, **check)


def _set_out(db: Session, s: TemplateSet) -> TemplateSetOut:
    files = [_out(t) for lang in LANGUAGES if (t := current_template(db, lang, s.id))]
    return TemplateSetOut(id=s.id, name=s.name, is_default=s.is_default, has_design=s.design is not None,
                          updated_by=s.updated_by, updated_at=s.updated_at, files=files)


def _get_set(db: Session, set_id: int) -> TemplateSet:
    s = db.get(TemplateSet, set_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Sjabloon niet gevonden")
    return s


def _commit_name(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Er bestaat al een sjabloon met die naam")


def _touch(s: TemplateSet, user: User) -> None:
    s.updated_by = user.name
    s.updated_at = datetime.now(timezone.utc)


def download_response(content: bytes, filename: str, inline: bool = False, media_type: str | None = None) -> Response:
    if media_type is None:
        from ..ai import media_type_for

        media_type = media_type_for(filename) or "application/octet-stream"
    disposition = "inline" if inline else "attachment"
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(filename)}"},
    )


@router.get("", response_model=list[TemplateSetOut])
def list_templates(db: Session = Depends(get_db)):
    sets = db.scalars(select(TemplateSet).order_by(TemplateSet.is_default.desc(), TemplateSet.name)).all()
    return [_set_out(db, s) for s in sets]


@router.get("/fields")
def field_catalog():
    """De velden die in de sjabloonmaker gesleept kunnen worden."""
    return FIELD_GROUPS


@router.post("", response_model=TemplateSetOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_feature("sjablonen"))])
def create_template(body: TemplateSetCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Nieuw sjabloon: een kopie van een bestaand sjabloon, of anders het ACE-ontwerp."""
    s = TemplateSet(name=body.name.strip(), is_default=db.scalar(select(TemplateSet.id).limit(1)) is None)
    _touch(s, user)
    if body.copy_from is not None:
        src = _get_set(db, body.copy_from)
        s.design = src.design
        for lang in LANGUAGES:
            if src.design is None and (t := current_template(db, lang, src.id)):
                s.files.append(DocTemplate(language=lang, filename=t.filename, content=t.content,
                                           uploaded_by=user.name))
    else:
        s.design = parse_design(None).model_dump_json()
    db.add(s)
    _commit_name(db)
    return _set_out(db, s)


@router.patch("/{set_id}", response_model=TemplateSetOut, dependencies=[Depends(require_feature("sjablonen"))])
def update_template(set_id: int, body: TemplateSetUpdate, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    s = _get_set(db, set_id)
    if body.name is not None:
        s.name = body.name.strip()
    if body.is_default:
        for other in db.scalars(select(TemplateSet).where(TemplateSet.id != s.id)):
            other.is_default = False
        s.is_default = True
    _touch(s, user)
    _commit_name(db)
    return _set_out(db, s)


@router.delete("/{set_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_feature("sjablonen"))])
def delete_template(set_id: int, db: Session = Depends(get_db)):
    s = _get_set(db, set_id)
    if s.is_default:
        raise HTTPException(status_code=400, detail="Duid eerst een ander sjabloon als standaard aan")
    db.delete(s)
    db.commit()


@router.post("/{set_id}/files", response_model=TemplateSetOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_feature("sjablonen"))])
async def upload_template(
    set_id: int,
    language: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Een Word-bestand opladen voor één taal (bv. na aanpassen in Word)."""
    s = _get_set(db, set_id)
    if language not in LANGUAGES:
        raise HTTPException(status_code=400, detail="Taal moet nl, fr of en zijn")
    if not (file.filename or "").lower().endswith(".docx"):
        raise HTTPException(status_code=400, detail="Enkel Word-bestanden (.docx)")
    content = await file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="Bestand is groter dan 15 MB")
    try:
        check_template(content)
    except TemplateInvalid as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    s.files.append(DocTemplate(language=language, filename=file.filename, content=content, uploaded_by=user.name))
    _touch(s, user)
    db.commit()
    return _set_out(db, s)


@router.get("/files/{template_id}/download")
def download_template(template_id: int, db: Session = Depends(get_db)):
    t = db.get(DocTemplate, template_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Sjabloon niet gevonden")
    return download_response(t.content, t.filename)


@router.get("/{set_id}/design", response_model=Design)
def get_design(set_id: int, db: Session = Depends(get_db)):
    """Het ontwerp; een sjabloon zonder ontwerp (enkel Word) begint van het ACE-ontwerp."""
    return parse_design(_get_set(db, set_id).design)


@router.put("/{set_id}/design", response_model=Design, dependencies=[Depends(require_feature("sjablonen"))])
def save_design(set_id: int, design: Design, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = _get_set(db, set_id)
    raw = design.model_dump_json()
    if len(raw) > MAX_DESIGN:
        raise HTTPException(status_code=400, detail="Het ontwerp is te groot (te grote afbeeldingen?)")
    s.design = raw
    _touch(s, user)
    db.commit()
    return design


def _build(design: Design, lang: str) -> bytes:
    unknown = unknown_fields(design)
    if unknown:
        raise HTTPException(status_code=400, detail=f"Onbekende velden in het ontwerp: {', '.join(unknown)}")
    try:
        content = build_docx(design, lang)
        check_template(content)
    except (DesignInvalid, TemplateInvalid) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return content


@router.get("/{set_id}/design/docx")
def design_docx(set_id: int, lang: str = Query("nl", pattern="^(nl|fr|en)$"), db: Session = Depends(get_db)):
    """Het ontwerp als Word-sjabloon (nog niet in gebruik), om te bekijken of verder te bewerken in Word."""
    s = _get_set(db, set_id)
    return download_response(_build(parse_design(s.design), lang), f"{s.name} - {lang.upper()}.docx")


@router.post("/{set_id}/publish", response_model=TemplateSetOut, dependencies=[Depends(require_feature("sjablonen"))])
def publish_design(set_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Het opgeslagen ontwerp in gebruik nemen: per taal een nieuw Word-sjabloon."""
    s = _get_set(db, set_id)
    design = parse_design(s.design)
    files = {lang: _build(design, lang) for lang in LANGUAGES}
    for lang, content in files.items():
        s.files.append(DocTemplate(language=lang, filename=f"{s.name} - {lang.upper()}.docx", content=content,
                                   uploaded_by=user.name))
    _touch(s, user)
    db.commit()
    return _set_out(db, s)


@router.get("/sample")
def sample_values(
    item_num: str = Query(min_length=1, max_length=50),
    lang: str = Query("nl", pattern="^(nl|fr|en)$"),
    erp: ErpSource = Depends(get_erp),
    user: User = Depends(get_current_user),
):
    """Waarden van een artikel, om in de sjabloonmaker een voorbeeld te tonen."""
    from .articles import detail

    try:
        article = detail(item_num.strip(), erp)
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    ctx = build_context(article, lang, user.name)
    values = {}
    for key, field in FIELDS.items():
        name = f"{key}_{lang}" if field.get("per_lang") else key
        if name in ctx:
            values[key] = str(ctx[name])
    specs = [{"label": s[f"label_{lang}"], "value": s[f"value_{lang}"], "value_all": s["value_all"]}
             for s in ctx["article"]["specs"]]
    return {"values": values, "specs": specs}
