import json
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..ai import FIELD_HELP, AiError, SupplierAnalysis, manual_analysis_prompt, parse_manual
from ..analysis import active_requirements, analysis_inputs, analyze_document, apply_analysis, summary
from ..db import get_db, get_session_factory
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..models import Dossier, DossierItem, Question, Requirement, SupplierDoc, SupplierFile, TemplateSet, User
from ..schemas import SupplierSummary
from ..features import require_feature
from ..security import get_current_user
from .common import get_ai_factory, read_upload
from .templates import download_response

router = APIRouter(prefix="/api", tags=["dossiers"], dependencies=[Depends(require_feature("dossiers"))])


class DossierCreate(BaseModel):
    supplier_name: str = Field(min_length=1, max_length=255)
    supplier_num: str = Field("", max_length=50)
    name: str = Field(min_length=1, max_length=255)


class DossierUpdate(BaseModel):
    supplier_name: str | None = None
    supplier_num: str | None = None
    name: str | None = None
    archived: bool | None = None
    template_set_id: int | None = None


class ItemIn(BaseModel):
    item_num: str = Field(min_length=1, max_length=50)


class ItemSelection(BaseModel):
    item_nums: list[str] = Field(max_length=5000)


class SupplierItemOut(BaseModel):
    item_num: str
    description: str
    supplier_item_num: str
    supplier_description: str
    groups: list[str]
    dossiers: list[str]  # andere dossiers van deze leverancier waarin het artikel al zit


class QuestionOut(BaseModel):
    id: int
    topic: str
    question: str
    options: list[str]
    answer: str
    answered_by: str


class FileOut(BaseModel):
    id: int
    filename: str
    media_type: str


class DocOut(BaseModel):
    id: int
    version: int
    current: bool
    uploaded_by: str
    created_at: datetime
    status: str
    error: str
    analyzed_at: datetime | None
    files: list[FileOut]


class DocDetail(DocOut):
    dossier_id: int
    analysis: dict | None
    overrides: dict
    questions: list[QuestionOut]
    summary: dict
    field_help: dict[str, str] = FIELD_HELP
    requirements: dict[int, str] = {}  # id -> "10/2011 Art. 12: Globale migratie"


class DossierOut(BaseModel):
    id: int
    supplier_name: str
    supplier_num: str
    name: str
    archived: bool
    template_set_id: int | None
    created_at: datetime
    item_count: int
    latest: DocOut | None
    summary: dict | None


class ItemOut(BaseModel):
    item_num: str
    description: str


class DossierDetail(DossierOut):
    items: list[ItemOut]
    documents: list[DocOut]


class AnswerIn(BaseModel):
    answer: str = Field(min_length=1, max_length=2000)


class ManualResult(BaseModel):
    text: str


class FieldEdit(BaseModel):
    key: str
    lang: str = Field(pattern="^(nl|fr|en)$")
    value: str = Field(max_length=5000)


def _doc_out(doc: SupplierDoc, current: bool) -> DocOut:
    return DocOut(
        id=doc.id, version=doc.version, current=current, uploaded_by=doc.uploaded_by, created_at=doc.created_at,
        status=doc.status, error=doc.error, analyzed_at=doc.analyzed_at,
        files=[FileOut(id=f.id, filename=f.filename, media_type=f.media_type) for f in doc.files],
    )


def _question_out(q: Question) -> QuestionOut:
    return QuestionOut(id=q.id, topic=q.topic, question=q.question, options=json.loads(q.options or "[]"),
                       answer=q.answer, answered_by=q.answered_by)


def _requirement_names(db: Session, analysis: dict | None) -> dict[int, str]:
    ids = {c["requirement_id"] for c in (analysis or {}).get("checks", [])}
    if not ids:
        return {}
    reqs = db.scalars(select(Requirement).where(Requirement.id.in_(ids))).all()
    return {r.id: f"{r.regulation.reference or r.regulation.name} {r.code}: {r.title}" for r in reqs}


def _doc_detail(doc: SupplierDoc) -> DocDetail:
    from sqlalchemy.orm import object_session

    latest = doc.dossier.documents[0] if doc.dossier.documents else None
    analysis = json.loads(doc.analysis) if doc.analysis else None
    return DocDetail(
        **_doc_out(doc, latest is doc).model_dump(),
        dossier_id=doc.dossier_id,
        analysis=analysis,
        requirements=_requirement_names(object_session(doc), analysis),
        overrides=json.loads(doc.overrides) if doc.overrides else {},
        questions=[_question_out(q) for q in doc.questions],
        summary=summary(doc),
    )


def _dossier_out(d: Dossier) -> DossierOut:
    latest = d.documents[0] if d.documents else None
    return DossierOut(
        id=d.id, supplier_name=d.supplier_name, supplier_num=d.supplier_num, name=d.name, archived=d.archived,
        template_set_id=d.template_set_id, created_at=d.created_at, item_count=len(d.items),
        latest=_doc_out(latest, True) if latest else None, summary=summary(latest) if latest else None,
    )


def _dossier_detail(d: Dossier) -> DossierDetail:
    return DossierDetail(
        **_dossier_out(d).model_dump(),
        items=[ItemOut(item_num=i.item_num, description=i.description) for i in d.items],
        documents=[_doc_out(doc, n == 0) for n, doc in enumerate(d.documents)],
    )


def _get_dossier(db: Session, dossier_id: int) -> Dossier:
    d = db.get(Dossier, dossier_id)
    if d is None:
        raise HTTPException(status_code=404, detail="Dossier niet gevonden")
    return d


def _get_doc(db: Session, doc_id: int) -> SupplierDoc:
    doc = db.get(SupplierDoc, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document niet gevonden")
    return doc


def _erp_call(fn, *args):
    try:
        return fn(*args)
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/suppliers", response_model=list[SupplierSummary])
def search_suppliers(q: str = Query("", max_length=100), erp: ErpSource = Depends(get_erp)):
    return _erp_call(erp.search_suppliers, q, 50)


@router.get("/dossiers/{dossier_id}/supplier-items", response_model=list[SupplierItemOut])
def supplier_items(dossier_id: int, db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)):
    """Alle artikels die ACE bij de leverancier van dit dossier koopt, met de dossiers waar ze al in zitten."""
    d = _get_dossier(db, dossier_id)
    if not d.supplier_num:
        raise HTTPException(status_code=400, detail="Dit dossier is niet aan een leverancier uit het ERP gekoppeld")
    others = db.scalars(
        select(Dossier).where(Dossier.supplier_num == d.supplier_num, Dossier.id != d.id, Dossier.archived.is_(False))
    ).all()
    where: dict[str, list[str]] = {}
    for o in others:
        for i in o.items:
            where.setdefault(i.item_num, []).append(o.name)
    return [
        SupplierItemOut(**item.model_dump(), dossiers=where.get(item.item_num, []))
        for item in _erp_call(erp.supplier_items, d.supplier_num)
    ]


@router.put("/dossiers/{dossier_id}/items", response_model=DossierDetail)
def set_items(dossier_id: int, body: ItemSelection, db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)):
    """De aangevinkte artikels van de leverancier worden de artikels van dit dossier."""
    d = _get_dossier(db, dossier_id)
    if not d.supplier_num:
        raise HTTPException(status_code=400, detail="Dit dossier is niet aan een leverancier uit het ERP gekoppeld")
    available = {i.item_num: i for i in _erp_call(erp.supplier_items, d.supplier_num)}
    wanted = set(body.item_nums)
    unknown = wanted - set(available) - {i.item_num for i in d.items}
    if unknown:
        raise HTTPException(status_code=400, detail=f"Niet van deze leverancier: {', '.join(sorted(unknown))}")
    for i in list(d.items):
        if i.item_num not in wanted:
            d.items.remove(i)
    present = {i.item_num for i in d.items}
    for num in sorted(wanted - present):
        d.items.append(DossierItem(item_num=num, description=available[num].description[:255]))
    db.commit()
    db.refresh(d)
    return _dossier_detail(d)


@router.get("/dossiers", response_model=list[DossierOut])
def list_dossiers(archived: bool = False, db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Dossier).where(Dossier.archived.is_(archived)).order_by(Dossier.supplier_name, Dossier.name)
    ).all()
    return [_dossier_out(d) for d in rows]


@router.post("/dossiers", response_model=DossierDetail, status_code=status.HTTP_201_CREATED)
def create_dossier(body: DossierCreate, db: Session = Depends(get_db)):
    d = Dossier(**body.model_dump())
    db.add(d)
    db.commit()
    return _dossier_detail(d)


@router.get("/dossiers/{dossier_id}", response_model=DossierDetail)
def get_dossier(dossier_id: int, db: Session = Depends(get_db)):
    return _dossier_detail(_get_dossier(db, dossier_id))


@router.patch("/dossiers/{dossier_id}", response_model=DossierDetail)
def update_dossier(dossier_id: int, body: DossierUpdate, db: Session = Depends(get_db)):
    d = _get_dossier(db, dossier_id)
    if body.template_set_id is not None and db.get(TemplateSet, body.template_set_id) is None:
        raise HTTPException(status_code=404, detail="Sjabloon niet gevonden")
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(d, key, value)
    db.commit()
    return _dossier_detail(d)


@router.post("/dossiers/{dossier_id}/items", response_model=DossierDetail)
def add_item(dossier_id: int, body: ItemIn, db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)):
    d = _get_dossier(db, dossier_id)
    item_num = body.item_num.strip()
    try:
        article = erp.get_article(item_num)
    except ErpError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    if article is None:
        raise HTTPException(status_code=404, detail=f"Artikel {item_num} bestaat niet in het ERP")
    if not any(i.item_num == article.item_num for i in d.items):
        d.items.append(DossierItem(item_num=article.item_num, description=article.description[:255]))
        db.commit()
    return _dossier_detail(d)


@router.delete("/dossiers/{dossier_id}/items/{item_num}", response_model=DossierDetail)
def remove_item(dossier_id: int, item_num: str, db: Session = Depends(get_db)):
    d = _get_dossier(db, dossier_id)
    for i in list(d.items):
        if i.item_num == item_num:
            d.items.remove(i)
    db.commit()
    return _dossier_detail(d)


@router.post("/dossiers/{dossier_id}/documents", response_model=DocDetail, status_code=status.HTTP_201_CREATED)
async def upload_document(
    dossier_id: int,
    background: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    factory: sessionmaker = Depends(get_session_factory),
    ai_factory=Depends(get_ai_factory),
):
    """Nieuwe versie van de leveranciers-DoC (eerste bestand = de DoC, de rest = bijlagen)."""
    d = _get_dossier(db, dossier_id)
    if not files:
        raise HTTPException(status_code=400, detail="Geen bestanden")
    read = [await read_upload(f) for f in files]
    version = max((doc.version for doc in d.documents), default=0) + 1
    doc = SupplierDoc(dossier_id=d.id, version=version, uploaded_by=user.name,
                      files=[SupplierFile(filename=n, media_type=m, content=c) for n, m, c in read])
    db.add(doc)
    db.commit()
    db.refresh(d)
    background.add_task(analyze_document, factory, ai_factory, doc.id)
    return _doc_detail(doc)


@router.get("/documents/{doc_id}", response_model=DocDetail)
def get_document(doc_id: int, db: Session = Depends(get_db)):
    return _doc_detail(_get_doc(db, doc_id))


@router.get("/documents/{doc_id}/files/{file_id}")
def get_file(doc_id: int, file_id: int, db: Session = Depends(get_db)):
    f = db.get(SupplierFile, file_id)
    if f is None or f.doc_id != doc_id:
        raise HTTPException(status_code=404, detail="Bestand niet gevonden")
    return download_response(f.content, f.filename, inline=True, media_type=f.media_type)


@router.post("/documents/{doc_id}/analyze", response_model=DocDetail)
def reanalyze(
    doc_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    factory: sessionmaker = Depends(get_session_factory),
    ai_factory=Depends(get_ai_factory),
):
    doc = _get_doc(db, doc_id)
    if doc.status == "bezig":
        raise HTTPException(status_code=409, detail="De analyse loopt al")
    doc.status = "nieuw"
    db.commit()
    background.add_task(analyze_document, factory, ai_factory, doc.id)
    return _doc_detail(doc)


@router.get("/documents/{doc_id}/manual-prompt")
def manual_prompt(doc_id: int, db: Session = Depends(get_db)) -> dict:
    """Opdracht om samen met de bestanden in Claude Desktop te plakken (zonder API-sleutel)."""
    doc = _get_doc(db, doc_id)
    answers, articles = analysis_inputs(doc)
    return {"prompt": manual_analysis_prompt([f.filename for f in doc.files], active_requirements(db), answers, articles)}


@router.post("/documents/{doc_id}/manual-result", response_model=DocDetail)
def manual_result(doc_id: int, body: ManualResult, db: Session = Depends(get_db)):
    doc = _get_doc(db, doc_id)
    try:
        result = parse_manual(body.text, SupplierAnalysis)
    except AiError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    valid = {r["id"] for r in active_requirements(db)}
    unknown = sorted({c.requirement_id for c in result.checks} - valid)
    if unknown:
        raise HTTPException(status_code=400, detail=f"Onbekende eis-nummers in het antwoord: {unknown}")
    doc.error = ""
    apply_analysis(db, doc, result)
    return _doc_detail(doc)


@router.post("/questions/{question_id}/answer", response_model=QuestionOut)
def answer_question(question_id: int, body: AnswerIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    from datetime import timezone

    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(status_code=404, detail="Vraag niet gevonden")
    q.answer, q.answered_by, q.answered_at = body.answer.strip(), user.name, datetime.now(timezone.utc)
    db.commit()
    return _question_out(q)


@router.patch("/documents/{doc_id}/fields", response_model=DocDetail)
def edit_field(doc_id: int, body: FieldEdit, db: Session = Depends(get_db)):
    """Een waarde voor de DoC zelf aanpassen; die wint van wat de AI vond."""
    if body.key not in FIELD_HELP:
        raise HTTPException(status_code=400, detail="Onbekend veld")
    doc = _get_doc(db, doc_id)
    overrides = json.loads(doc.overrides) if doc.overrides else {}
    overrides.setdefault(body.key, {})[body.lang] = body.value
    doc.overrides = json.dumps(overrides, ensure_ascii=False)
    db.commit()
    return _doc_detail(doc)
