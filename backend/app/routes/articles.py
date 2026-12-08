from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..erp import ErpSource, get_erp
from ..erp.base import ErpError
from ..schemas import ArticleDetail, ArticleSummary
from ..security import get_current_user

router = APIRouter(prefix="/api/articles", tags=["articles"], dependencies=[Depends(get_current_user)])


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
