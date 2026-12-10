import json
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..ai import (
    FIELD_HELP, AiError, BlockTranslation, SupplierAnalysis, manual_analysis_prompt, manual_translate_prompt,
    parse_manual,
)
from ..blocks import BlockError, can_mark, extract, find, page_count, render_page, slot_key
from ..analysis import active_requirements, analysis_inputs, analyze_document, apply_analysis, summary
from ..db import get_db, get_session_factory
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..models import (
    Dossier, DossierItem, Question, Requirement, SupplierBlock, SupplierDoc, SupplierFile, TemplateSet, User,
)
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
    has_location: bool  # de AI gaf aan waar in het document het stuk staat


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


class BlockOut(BaseModel):
    id: int
    file_id: int
    page: int
    x: float
    y: float
    w: float
    h: float
    slot: str
    key: str  # invulplek in het Word-sjabloon
    mode: str
    original: str
    text_nl: str
    text_fr: str
    text_en: str
    has_image: bool
    doubt: str
    created_by: str


class BlockCreate(BaseModel):
    file_id: int
    page: int = Field(0, ge=0)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0.005, le=1)
    h: float = Field(gt=0.005, le=1)
    slot: str = Field(min_length=1, max_length=80)
    mode: str = Field("text", pattern="^(text|image)$")


class BlockUpdate(BaseModel):
    slot: str | None = Field(None, min_length=1, max_length=80)
    mode: str | None = Field(None, pattern="^(text|image)$")
    text_nl: str | None = Field(None, max_length=20000)
    text_fr: str | None = Field(None, max_length=20000)
    text_en: str | None = Field(None, max_length=20000)


class DocDetail(DocOut):
    dossier_id: int
    analysis: dict | None
    overrides: dict
    questions: list[QuestionOut]
    summary: dict
    field_help: dict[str, str] = FIELD_HELP
    requirements: dict[int, str] = {}  # id -> "10/2011 Art. 12: Globale migratie"
    blocks: list[BlockOut] = []
    previous_blocks: int = 0  # blokken in de vorige versie, om over te nemen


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


def _block_out(b: SupplierBlock) -> BlockOut:
    return BlockOut(
        id=b.id, file_id=b.file_id, page=b.page, x=b.x, y=b.y, w=b.w, h=b.h, slot=b.slot, key=slot_key(b.slot),
        mode=b.mode, original=b.original, text_nl=b.text_nl, text_fr=b.text_fr, text_en=b.text_en,
        has_image=b.image is not None, doubt=b.doubt, created_by=b.created_by,
    )


def _question_out(q: Question) -> QuestionOut:
    return QuestionOut(id=q.id, topic=q.topic, question=q.question, options=json.loads(q.options or "[]"),
                       answer=q.answer, answered_by=q.answered_by, has_location=bool(q.file or q.page or q.quote))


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
        blocks=[_block_out(b) for b in doc.blocks],
        previous_blocks=len(prev.blocks) if (prev := _previous_with_blocks(doc)) else 0,
    )


def _previous_with_blocks(doc: SupplierDoc) -> SupplierDoc | None:
    """De meest recente vorige versie van dit dossier die blokken heeft."""
    for other in doc.dossier.documents:  # nieuwste eerst
        if other.version < doc.version and other.blocks:
            return other
    return None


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


# ---------- Blokken aanduiden in het leveranciersdocument ----------

def _get_file(db: Session, doc_id: int, file_id: int) -> SupplierFile:
    f = db.get(SupplierFile, file_id)
    if f is None or f.doc_id != doc_id:
        raise HTTPException(status_code=404, detail="Bestand niet gevonden")
    return f


def _get_block(db: Session, block_id: int) -> SupplierBlock:
    b = db.get(SupplierBlock, block_id)
    if b is None:
        raise HTTPException(status_code=404, detail="Blok niet gevonden")
    return b


@router.get("/documents/{doc_id}/files/{file_id}/pages")
def file_pages(doc_id: int, file_id: int, db: Session = Depends(get_db)) -> dict:
    """Aantal pagina's; 0 = dit bestand kan niet getoond worden om blokken aan te duiden (Word, Excel)."""
    f = _get_file(db, doc_id, file_id)
    try:
        return {"pages": page_count(f.content, f.media_type) if can_mark(f.media_type) else 0}
    except BlockError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/documents/{doc_id}/files/{file_id}/pages/{page}")
def file_page(doc_id: int, file_id: int, page: int, db: Session = Depends(get_db)):
    from fastapi.responses import Response

    f = _get_file(db, doc_id, file_id)
    try:
        png = render_page(f.content, f.media_type, page)
    except BlockError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/documents/{doc_id}/blocks", response_model=DocDetail, status_code=status.HTTP_201_CREATED)
def create_block(doc_id: int, body: BlockCreate, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """Een kader op de pagina wordt een blok: de tekst erin en een uitsnede als afbeelding."""
    doc = _get_doc(db, doc_id)
    f = _get_file(db, doc_id, body.file_id)
    box = (body.x, body.y, min(body.w, 1 - body.x), min(body.h, 1 - body.y))
    try:
        text, png = extract(f.content, f.media_type, body.page, box)
    except BlockError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    doc.blocks.append(SupplierBlock(
        file_id=f.id, page=body.page, x=box[0], y=box[1], w=box[2], h=box[3], slot=body.slot.strip(),
        mode=body.mode, original=text, text_nl=text, text_fr=text, text_en=text, image=png, created_by=user.name,
        doubt="" if text or body.mode == "image" else
        "Geen tekst gevonden in dit kader (gescand document?). Laat de AI de tekst lezen, typ ze zelf of neem het kader als afbeelding over.",
    ))
    db.commit()
    return _doc_detail(doc)


@router.patch("/blocks/{block_id}", response_model=DocDetail)
def update_block(block_id: int, body: BlockUpdate, db: Session = Depends(get_db)):
    b = _get_block(db, block_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(b, key, value.strip() if key == "slot" else value)
    if any(k.startswith("text_") for k in body.model_dump(exclude_unset=True)):
        b.doubt = ""  # de gebruiker heeft de tekst nagekeken
    db.commit()
    return _doc_detail(b.doc)


@router.delete("/blocks/{block_id}", response_model=DocDetail)
def delete_block(block_id: int, db: Session = Depends(get_db)):
    b = _get_block(db, block_id)
    doc = b.doc
    doc.blocks.remove(b)
    db.commit()
    return _doc_detail(doc)


@router.get("/blocks/{block_id}/image")
def block_image(block_id: int, db: Session = Depends(get_db)):
    from fastapi.responses import Response

    b = _get_block(db, block_id)
    if b.image is None:
        raise HTTPException(status_code=404, detail="Dit blok heeft geen afbeelding")
    return Response(b.image, media_type="image/png")


def _apply_translation(db: Session, b: SupplierBlock, t: BlockTranslation) -> DocDetail:
    b.text_nl, b.text_fr, b.text_en, b.doubt = t.text_nl, t.text_fr, t.text_en, t.doubt
    db.commit()
    return _doc_detail(b.doc)


@router.post("/blocks/{block_id}/translate", response_model=DocDetail)
def translate_block(block_id: int, db: Session = Depends(get_db), ai_factory=Depends(get_ai_factory)):
    """De AI vertaalt het blok naar NL, FR en EN (en leest een scan zelf)."""
    b = _get_block(db, block_id)
    if ai_factory is None:
        raise HTTPException(status_code=409, detail="Geen AI-sleutel: gebruik de handmatige vertaling")
    try:
        result = ai_factory().translate_block(b.original, b.image)
    except AiError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return _apply_translation(db, b, result)


@router.get("/blocks/{block_id}/manual-prompt")
def block_manual_prompt(block_id: int, db: Session = Depends(get_db)) -> dict:
    return {"prompt": manual_translate_prompt(_get_block(db, block_id).original)}


@router.post("/blocks/{block_id}/manual-result", response_model=DocDetail)
def block_manual_result(block_id: int, body: ManualResult, db: Session = Depends(get_db)):
    b = _get_block(db, block_id)
    try:
        result = parse_manual(body.text, BlockTranslation)
    except AiError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _apply_translation(db, b, result)


@router.get("/block-slots")
def block_slots(db: Session = Depends(get_db)) -> list[str]:
    """Namen van sjabloonblokken die al gebruikt worden (in dossiers en in sjabloonontwerpen)."""
    from ..template_design import parse_design

    names = set(db.scalars(select(SupplierBlock.slot).distinct()).all())
    for s in db.scalars(select(TemplateSet)).all():
        if getattr(s, "design", None):
            try:
                names.update(b.slot for b in parse_design(s.design).blocks if b.type == "supplier" and b.slot)
            except ValueError:
                pass
    return sorted(names, key=str.lower)


@router.post("/documents/{doc_id}/blocks/copy-previous", response_model=DocDetail)
def copy_previous_blocks(doc_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Dezelfde kaders als in de vorige versie, opnieuw uitgelezen uit de nieuwe bestanden.

    Bestanden worden gekoppeld op naam, anders op volgorde. Een kader op een pagina die niet meer
    bestaat, wordt overgeslagen. De gebruiker kijkt de blokken daarna na (doubt).
    """
    doc = _get_doc(db, doc_id)
    prev = _previous_with_blocks(doc)
    if prev is None:
        raise HTTPException(status_code=404, detail="Geen vorige versie met blokken")
    by_name = {f.filename: f for f in doc.files if can_mark(f.media_type)}
    markable = [f for f in doc.files if can_mark(f.media_type)]
    prev_files = [f for f in prev.files if can_mark(f.media_type)]
    skipped = 0
    for b in prev.blocks:
        old = next((f for f in prev.files if f.id == b.file_id), None)
        target = by_name.get(old.filename) if old else None
        if target is None and old in prev_files and prev_files.index(old) < len(markable):
            target = markable[prev_files.index(old)]
        if target is None:
            skipped += 1
            continue
        try:
            text, png = extract(target.content, target.media_type, b.page, (b.x, b.y, b.w, b.h))
        except BlockError:
            skipped += 1
            continue
        doc.blocks.append(SupplierBlock(
            file_id=target.id, page=b.page, x=b.x, y=b.y, w=b.w, h=b.h, slot=b.slot, mode=b.mode, original=text,
            text_nl=text, text_fr=text, text_en=text, image=png, created_by=user.name,
            doubt=f"Overgenomen van versie {prev.version}: kijk na of het kader nog juist staat"
            + ("" if b.mode == "image" else " en vertaal de tekst opnieuw") + ".",
        ))
    db.commit()
    detail = _doc_detail(doc)
    if skipped:
        detail.error = (detail.error + " " if detail.error else "") + f"{skipped} blok(ken) konden niet overgenomen worden."
    return detail


@router.get("/questions/{question_id}/location")
def question_location(question_id: int, db: Session = Depends(get_db)) -> dict:
    """Waar het stuk staat waarover de vraag gaat: bestand, pagina en kaders om op te lichten."""
    q = db.get(Question, question_id)
    if q is None:
        raise HTTPException(status_code=404, detail="Vraag niet gevonden")
    files = q.doc.files
    f = next((x for x in files if x.filename == q.file), None)
    if f is None and q.file:
        f = next((x for x in files if q.file.lower() in x.filename.lower() or x.filename.lower() in q.file.lower()), None)
    page = max(0, q.page - 1)
    if f is None:
        # Geen (herkenbare) bestandsnaam: zoek het citaat in alle PDF's.
        for x in files:
            try:
                count = page_count(x.content, x.media_type) if can_mark(x.media_type) else 0
            except BlockError:
                continue
            pages = [page] if q.page else range(count)
            for p in pages:
                if p < count and q.quote and find(x.content, x.media_type, p, q.quote):
                    f, page = x, p
                    break
            if f:
                break
    if f is None:
        return {"file_id": None, "page": 0, "boxes": []}
    try:
        boxes = find(f.content, f.media_type, page, q.quote)
    except BlockError:
        boxes = []
    return {"file_id": f.id, "page": page, "boxes": [dict(zip("xywh", b)) for b in boxes]}
