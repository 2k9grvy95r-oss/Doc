"""Pagina's van leveranciersdocumenten tonen en aangeduide blokken eruit halen.

PDF's worden met PyMuPDF als afbeelding getoond, zodat de gebruiker er een kader over kan
trekken. Een afbeelding (foto, scan als jpg/png) is één pagina. Word/Excel hebben geen
vaste pagina's en kunnen hier niet aangeduid worden.
"""

from __future__ import annotations

import re
import unicodedata

from .ai import IMAGES, PDF


class BlockError(ValueError):
    pass


def can_mark(media_type: str) -> bool:
    return media_type == PDF or media_type in IMAGES


def slot_key(slot: str) -> str:
    """Naam van het sjabloonblok -> invulplek in Word, bv. "Wettelijke referenties" -> blok_wettelijke_referenties."""
    plain = unicodedata.normalize("NFKD", slot).encode("ascii", "ignore").decode().lower()
    return "blok_" + (re.sub(r"[^a-z0-9]+", "_", plain).strip("_") or "zonder_naam")


def _pdf(content: bytes):
    import pymupdf

    try:
        return pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:  # pymupdf gooit eigen fouttypes
        raise BlockError("Dit PDF-bestand kan niet geopend worden") from exc


def page_count(content: bytes, media_type: str) -> int:
    if media_type in IMAGES:
        return 1
    if media_type != PDF:
        return 0
    with _pdf(content) as doc:
        return doc.page_count


def render_page(content: bytes, media_type: str, page: int, dpi: int = 110) -> bytes:
    """De pagina als PNG."""
    if media_type in IMAGES:
        if page != 0:
            raise BlockError("Een afbeelding heeft maar één pagina")
        return _image_png(content)
    if media_type != PDF:
        raise BlockError("Enkel PDF's en afbeeldingen kunnen getoond worden")
    with _pdf(content) as doc:
        if not 0 <= page < doc.page_count:
            raise BlockError("Deze pagina bestaat niet")
        return doc[page].get_pixmap(dpi=dpi).tobytes("png")


def _image_png(content: bytes):
    import pymupdf

    try:
        return pymupdf.Pixmap(content).tobytes("png")
    except Exception as exc:
        raise BlockError("Deze afbeelding kan niet gelezen worden") from exc


def extract(content: bytes, media_type: str, page: int, box: tuple[float, float, float, float]) -> tuple[str, bytes]:
    """Tekst en een PNG-uitsnede van het kader (x, y, w, h als fractie van de pagina).

    Een scan heeft geen tekstlaag: dan is de tekst leeg en blijft de uitsnede over.
    """
    import pymupdf

    x, y, w, h = box
    if media_type in IMAGES:
        pix = pymupdf.Pixmap(content)
        if pix.alpha:
            pix = pymupdf.Pixmap(pix, 0)
        doc = pymupdf.open()
        pg = doc.new_page(width=pix.width, height=pix.height)
        pg.insert_image(pg.rect, pixmap=pix)
        text = ""
    elif media_type == PDF:
        doc = _pdf(content)
        if not 0 <= page < doc.page_count:
            raise BlockError("Deze pagina bestaat niet")
        pg = doc[page]
        text = None
    else:
        raise BlockError("Enkel in PDF's en afbeeldingen kan een blok aangeduid worden")
    with doc:
        r = pg.rect
        clip = pymupdf.Rect(r.x0 + x * r.width, r.y0 + y * r.height,
                            r.x0 + (x + w) * r.width, r.y0 + (y + h) * r.height)
        if text is None:
            text = pg.get_text("text", clip=clip, sort=True)
        png = pg.get_pixmap(clip=clip, dpi=200).tobytes("png")
    return _tidy(text), png


def find(content: bytes, media_type: str, page: int, quote: str) -> list[tuple[float, float, float, float]]:
    """Waar het stukje tekst op de pagina staat (als fracties). Leeg bij een scan of als het niet gevonden wordt."""
    if media_type != PDF or not quote.strip():
        return []
    with _pdf(content) as doc:
        if not 0 <= page < doc.page_count:
            return []
        pg = doc[page]
        r = pg.rect
        words = quote.split()
        hits = pg.search_for(" ".join(words))
        # Lukt het niet in één keer (regeleinde, koppelteken), zoek dan het begin en het einde apart.
        if not hits and len(words) >= 6:
            hits = pg.search_for(" ".join(words[:4])) + pg.search_for(" ".join(words[-4:]))
        return [((h.x0 - r.x0) / r.width, (h.y0 - r.y0) / r.height, h.width / r.width, h.height / r.height) for h in hits]


def _tidy(text: str) -> str:
    lines = [" ".join(line.split()) for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def png_size(png: bytes) -> tuple[int, int]:
    """Breedte en hoogte uit de PNG-kop."""
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise BlockError("Geen PNG")
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


__all__ = ["BlockError", "can_mark", "extract", "page_count", "png_size", "render_page", "slot_key"]
