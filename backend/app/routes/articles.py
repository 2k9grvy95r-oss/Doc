import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..db import get_db
from ..docgen import TemplateInvalid, block_context, build_context, render, supplier_context
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..models import SupplierDoc, User
from ..schemas import ArticleDetail, ArticleSummary
from ..features import require_feature
from ..security import get_current_user
from .templates import current_template, download_response

router = APIRouter(prefix="/api/articles", tags=["articles"], dependencies=[Depends(require_feature("artikels", "dossiers"))])


def _erp_unavailable(exc: ErpError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))


@router.get("", response_model=list[ArticleSummary])
def search(q: str = Query("", max_length=100), limit: int = Query(50, ge=1, le=200), erp: ErpSource = Depends(get_erp)):
    try:
        return erp.search_articles(q, limit)
    except ErpError as exc:
        raise _erp_unavailable(exc)


@router.get("/{item_num}", response_model=ArticleDetail)
def detail(item_num: str, erp: ErpSource = Depends(get_erp)):
    try:
        article = erp.get_article(item_num)
    except ErpError as exc:
        raise _erp_unavailable(exc)
    if article is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artikel niet gevonden")
    return article


@router.get("/{item_num}/productfiche")
def productfiche(
    item_num: str,
    lang: str = Query("nl", pattern="^(nl|fr|en)$"),
    doc_id: int | None = Query(None, description="Leveranciers-DoC waarvan de waarden ingevuld worden"),
    template_id: int | None = Query(None, description="Sjabloon; zonder: het standaardsjabloon"),
    erp: ErpSource = Depends(get_erp),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Het sjabloon van deze taal, ingevuld met de gegevens van het artikel (Word)."""
    template = current_template(db, lang, template_id)
    if template is None:
        raise HTTPException(
            status_code=404,
            detail=f"Dit sjabloon heeft nog geen Word-bestand voor taal {lang.upper()}: neem het eerst in gebruik",
        )
    article = detail(item_num, erp)
    context = build_context(article, lang, user.name)
    if doc_id is not None:
        doc = db.get(SupplierDoc, doc_id)
        if doc is None:
            raise HTTPException(status_code=404, detail="Leveranciers-DoC niet gevonden")
        context.update(supplier_context(
            json.loads(doc.analysis) if doc.analysis else None,
            json.loads(doc.overrides) if doc.overrides else {},
            lang,
        ))
        context.update(block_context(doc.blocks, lang))
        context["version"] = str(doc.version)
    try:
        content = render(template.content, context)
    except TemplateInvalid as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return download_response(content, f"DoC {article.item_num} {lang.upper()}.docx")
