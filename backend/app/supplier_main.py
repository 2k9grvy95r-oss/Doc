"""Alleen het leveranciersportaal, om apart naar buiten te zetten (achter een reverse proxy).

Deze service kent enkel /api/leverancier/... en de pagina leveren.html; de interne ACE Portaal-
functies (archief, dossiers, planning, beheer) bestaan hier niet. Zo kan de firewall/proxy deze
poort openzetten zonder dat het interne portaal van buitenaf bereikbaar wordt.

Starten:  uvicorn app.supplier_main:app --host 127.0.0.1 --port 8001
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .routes import deliveries

app = FastAPI(title="ACE leveringen", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(deliveries.portal)

STATIC_DIR = Path(__file__).parent / "static"
if STATIC_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/leveren")

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> FileResponse:
        if path == "leveren" or path.startswith("leveren/"):
            return FileResponse(STATIC_DIR / "leveren.html")
        if path in ("favicon.svg",):
            return FileResponse(STATIC_DIR / path)
        raise HTTPException(status_code=404, detail="Niet gevonden")
