from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import get_db
from ..erp import ErpSource, get_erp
from ..erp.base import ErpError

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("")
def health(db: Session = Depends(get_db), erp: ErpSource = Depends(get_erp)) -> dict:
    db.execute(text("SELECT 1"))
    try:
        erp.ping()
        erp_status = "ok"
    except ErpError as exc:
        erp_status = f"fout: {exc}"
    return {"status": "ok", "database": "ok", "erp": erp_status, "erp_mode": erp.name}
