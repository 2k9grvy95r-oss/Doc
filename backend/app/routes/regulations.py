from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..ai import AiError, RequirementList, manual_regulation_prompt, parse_manual
from ..analysis import apply_requirements, extract_regulation, regulation_state
from ..db import get_db, get_session_factory
from ..models import Regulation, Requirement, User
from ..features import require_feature
from ..security import get_current_user
from .common import get_ai_factory, read_upload
from .templates import download_response

router = APIRouter(prefix="/api", tags=["regulations"], dependencies=[Depends(require_feature("regelgeving"))])


class RequirementOut(BaseModel):
    id: int
    code: str
    title: str
    text: str
    citation: str
    ai_severity: str
    severity: str
    severity_note: str


class RegulationOut(BaseModel):
    id: int
    name: str
    reference: str
    applies_from: date | None
    transition_end: date | None
    state: str
    filename: str
    status: str
    error: str
    archived: bool
    uploaded_by: str
    created_at: datetime
    requirement_count: int


class RegulationDetail(RegulationOut):
    requirements: list[RequirementOut]


class RegulationUpdate(BaseModel):
    name: str | None = None
    reference: str | None = None
    applies_from: date | None = None
    transition_end: date | None = None
    archived: bool | None = None


class ManualResult(BaseModel):
    text: str


class RequirementUpdate(BaseModel):
    severity: Literal["kritiek", "hoog", "beperkt"]
    severity_note: str = ""


def _out(reg: Regulation) -> RegulationOut:
    return RegulationOut(
        id=reg.id, name=reg.name, reference=reg.reference, applies_from=reg.applies_from,
        transition_end=reg.transition_end, state=regulation_state(reg), filename=reg.filename,
        status=reg.status, error=reg.error, archived=reg.archived, uploaded_by=reg.uploaded_by,
        created_at=reg.created_at, requirement_count=len(reg.requirements),
    )


def _detail(reg: Regulation) -> RegulationDetail:
    return RegulationDetail(
        **_out(reg).model_dump(),
        requirements=[RequirementOut.model_validate(r, from_attributes=True) for r in reg.requirements],
    )


def _get(db: Session, regulation_id: int) -> Regulation:
    reg = db.get(Regulation, regulation_id)
    if reg is None:
        raise HTTPException(status_code=404, detail="Regelgeving niet gevonden")
    return reg


@router.get("/regulations", response_model=list[RegulationOut])
def list_regulations(archived: bool = False, db: Session = Depends(get_db)):
    regs = db.scalars(select(Regulation).where(Regulation.archived.is_(archived)).order_by(Regulation.name)).all()
    return [_out(r) for r in regs]


@router.post("/regulations", response_model=RegulationOut, status_code=status.HTTP_201_CREATED)
async def upload_regulation(
    background: BackgroundTasks,
    name: str = Form(..., min_length=1, max_length=255),
    applies_from: date | None = Form(None),
    transition_end: date | None = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    factory: sessionmaker = Depends(get_session_factory),
    ai_factory=Depends(get_ai_factory),
):
    filename, _media, content = await read_upload(file)
    reg = Regulation(name=name, applies_from=applies_from, transition_end=transition_end,
                     filename=filename, content=content, uploaded_by=user.name)
    db.add(reg)
    db.commit()
    background.add_task(extract_regulation, factory, ai_factory, reg.id)
    return _out(reg)


@router.get("/regulations/{regulation_id}", response_model=RegulationDetail)
def get_regulation(regulation_id: int, db: Session = Depends(get_db)):
    return _detail(_get(db, regulation_id))


@router.patch("/regulations/{regulation_id}", response_model=RegulationDetail)
def update_regulation(regulation_id: int, body: RegulationUpdate, db: Session = Depends(get_db)):
    reg = _get(db, regulation_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(reg, key, value)
    db.commit()
    return _detail(reg)


@router.post("/regulations/{regulation_id}/extract", response_model=RegulationOut)
def reextract(
    regulation_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    factory: sessionmaker = Depends(get_session_factory),
    ai_factory=Depends(get_ai_factory),
):
    reg = _get(db, regulation_id)
    reg.status = "nieuw"
    db.commit()
    background.add_task(extract_regulation, factory, ai_factory, reg.id)
    return _out(reg)


@router.get("/regulations/{regulation_id}/manual-prompt")
def manual_prompt(regulation_id: int, db: Session = Depends(get_db)) -> dict:
    """Opdracht om samen met het bestand in Claude Desktop te plakken (zonder API-sleutel)."""
    reg = _get(db, regulation_id)
    return {"prompt": manual_regulation_prompt(reg.name, reg.filename)}


@router.post("/regulations/{regulation_id}/manual-result", response_model=RegulationDetail)
def manual_result(regulation_id: int, body: ManualResult, db: Session = Depends(get_db)):
    reg = _get(db, regulation_id)
    try:
        result = parse_manual(body.text, RequirementList)
    except AiError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    reg.error = ""
    apply_requirements(db, reg, result)
    return _detail(reg)


@router.get("/regulations/{regulation_id}/download")
def download_regulation(regulation_id: int, db: Session = Depends(get_db)):
    reg = _get(db, regulation_id)
    return download_response(reg.content, reg.filename, inline=True)


@router.patch("/requirements/{requirement_id}", response_model=RequirementOut)
def update_requirement(requirement_id: int, body: RequirementUpdate, db: Session = Depends(get_db)):
    req = db.get(Requirement, requirement_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Eis niet gevonden")
    if body.severity != req.ai_severity and not body.severity_note.strip():
        raise HTTPException(status_code=400, detail="Geef een uitleg waarom je de ernst aanpast")
    req.severity, req.severity_note = body.severity, body.severity_note.strip()
    db.commit()
    return RequirementOut.model_validate(req, from_attributes=True)
