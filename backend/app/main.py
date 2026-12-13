import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .erp import get_erp
from .routes import archive, articles, auth, auth_ms, dashboard, deliveries, departments, dossiers, features, health, invoices, planning, regulations, reps, search, templates, users

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("docapp")


def _keep_erp_cache_warm(stop: threading.Event) -> None:
    """Haal de ERP-indexwaarden op bij het starten en vernieuw ze elk uur op de achtergrond."""
    erp = get_erp()
    refresh = getattr(erp, "refresh", None)
    if refresh is None:
        return
    while not stop.is_set():
        try:
            refresh()
        except Exception:  # het ERP kan even onbereikbaar zijn; later opnieuw
            log.exception("ERP-cache vernieuwen mislukt")
        warm_sales = getattr(erp, "warm_sales", None)
        if warm_sales is not None:  # cijfers voor de vertegenwoordigers klaarzetten
            try:
                warm_sales()
            except Exception:
                log.exception("Verkoopcijfers vooraf ophalen mislukt")
        stop.wait(300)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop = threading.Event()
    threading.Thread(target=_keep_erp_cache_warm, args=(stop,), daemon=True, name="erp-cache").start()
    from . import mailbox
    from .db import SessionLocal

    threading.Thread(target=mailbox.keep_polling, args=(stop, SessionLocal, get_erp), daemon=True,
                     name="facturenmailbox").start()
    yield
    stop.set()


app = FastAPI(title="DoC-app", version="0.1.0", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(auth_ms.router)
app.include_router(users.router)
app.include_router(articles.router)
app.include_router(health.router)
app.include_router(templates.router)
app.include_router(regulations.router)
app.include_router(dossiers.router)
app.include_router(dashboard.router)
app.include_router(archive.router)
app.include_router(departments.router)
app.include_router(planning.router)
app.include_router(features.router)
app.include_router(deliveries.planning)
app.include_router(deliveries.portal)
app.include_router(invoices.router)
app.include_router(search.router)
app.include_router(reps.router)
app.include_router(reps.actions_router)

# De gebouwde frontend (frontend/dist) wordt naar app/static gekopieerd en hier geserveerd.
STATIC_DIR = Path(__file__).parent / "static"
if STATIC_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Niet gevonden")
        file = (STATIC_DIR / path).resolve()
        if path and file.is_file() and STATIC_DIR.resolve() in file.parents:
            return FileResponse(file)
        # Het leveranciersportaal is een aparte pagina (leveren.html) in dezelfde build.
        if (path == "leveren" or path.startswith("leveren/")) and (STATIC_DIR / "leveren.html").is_file():
            return FileResponse(STATIC_DIR / "leveren.html")
        # De gsm-app voor de vertegenwoordigers is ook een aparte pagina.
        if (path == "vertegenwoordiger" or path.startswith("vertegenwoordiger/")) and \
                (STATIC_DIR / "vertegenwoordiger.html").is_file():
            return FileResponse(STATIC_DIR / "vertegenwoordiger.html")
        return FileResponse(STATIC_DIR / "index.html")
