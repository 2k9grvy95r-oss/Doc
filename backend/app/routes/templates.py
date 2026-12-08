from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..docgen import LANGUAGES, TemplateInvalid, check_template
from ..models import DocTemplate, User
from ..security import get_current_user

router = APIRouter(prefix="/api/templates", tags=["templates"], dependencies=[Depends(get_current_user)])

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


def current_template(db: Session, language: str) -> DocTemplate | None:
    return db.scalars(
        select(DocTemplate).where(DocTemplate.language == language).order_by(DocTemplate.id.desc()).limit(1)
    ).first()


def _out(t: DocTemplate) -> TemplateOut:
    try:
        check = check_template(t.content)
    except TemplateInvalid:
        check = {"fields": [], "unknown": []}
    return TemplateOut(id=t.id, language=t.language, filename=t.filename, uploaded_by=t.uploaded_by,
                       created_at=t.created_at, **check)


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


@router.get("", response_model=list[TemplateOut])
def list_templates(db: Session = Depends(get_db)):
    """Het sjabloon dat per taal in gebruik is."""
    return [_out(t) for lang in LANGUAGES if (t := current_template(db, lang))]


@router.post("", response_model=TemplateOut, status_code=status.HTTP_201_CREATED)
async def upload_template(
    language: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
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
    t = DocTemplate(language=language, filename=file.filename, content=content, uploaded_by=user.name)
    db.add(t)
    db.commit()
    return _out(t)


@router.get("/{template_id}/download")
def download_template(template_id: int, db: Session = Depends(get_db)):
    t = db.get(DocTemplate, template_id)
    if t is None:
        raise HTTPException(status_code=404, detail="Sjabloon niet gevonden")
    return download_response(t.content, t.filename)
