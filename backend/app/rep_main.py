"""Alleen het gedeelte voor de vertegenwoordigers, om apart naar buiten te zetten (achter de reverse proxy).

Deze service kent enkel:
- de pagina /vertegenwoordiger (gsm/tablet),
- aanmelden met Microsoft (Office 365 + MFA); aanmelden met een Windows-wachtwoord bestaat hier niet,
- /api/vertegenwoordigers/... en /api/acties/... .
Wie hier binnenkomt, moet in Beheer > Gebruikers "Van buitenaf" aangevinkt hebben.

Starten:  uvicorn app.rep_main:app --host 127.0.0.1 --port 8002 --proxy-headers
"""

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .models import User
from .routes import auth_ms, reps
from .security import get_current_user, oauth2_scheme
from .db import get_db

log = logging.getLogger("docapp.vertegenwoordigers")


def _keep_warm(stop: threading.Event) -> None:
    """Cijfers voor de vertegenwoordigers elke 5 minuten vooraf ophalen, zodat de gsm-app snel opent."""
    from .erp import get_erp

    erp = get_erp()
    while not stop.is_set():
        for name in ("refresh", "warm_sales"):
            fn = getattr(erp, name, None)
            if fn is None:
                continue
            try:
                fn()
            except Exception:  # het ERP kan even onbereikbaar zijn; later opnieuw
                log.exception("ERP-cache vernieuwen mislukt")
        stop.wait(300)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop = threading.Event()
    threading.Thread(target=_keep_warm, args=(stop,), daemon=True, name="erp-verkoop").start()
    yield
    stop.set()


app = FastAPI(title="ACE vertegenwoordigers", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=lifespan)
app.state.remote_only = True


def remote_user(token: str = Depends(oauth2_scheme), db=Depends(get_db)) -> User:
    user = get_current_user(token, db)
    if not user.remote_access:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Je mag nog niet van buitenaf aanmelden. Vraag het aan de beheerder.")
    return user


app.dependency_overrides[get_current_user] = remote_user
app.include_router(auth_ms.router)
app.include_router(reps.router)
app.include_router(reps.actions_router)


@app.get("/api/auth/me", include_in_schema=False)
def me(user: User = Depends(get_current_user)):
    from .schemas import UserOut

    return UserOut.model_validate(user)


STATIC_DIR = Path(__file__).parent / "static"
if STATIC_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/vertegenwoordiger")

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> FileResponse:
        if path == "vertegenwoordiger" or path.startswith("vertegenwoordiger/"):
            return FileResponse(STATIC_DIR / "vertegenwoordiger.html")
        if path in ("favicon.svg", "rep-manifest.webmanifest"):
            return FileResponse(STATIC_DIR / path)
        raise HTTPException(status_code=404, detail="Niet gevonden")
