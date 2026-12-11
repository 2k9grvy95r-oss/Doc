"""Documentenarchief: bestanden op schijf (per inhoud, dus nooit dubbel), gegevens in de databank."""

from __future__ import annotations

import hashlib
import re
import io
import logging
import mimetypes
import os
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from .config import get_settings
from .models import ArchiveDoc, ArchiveVersion, AuditLog

log = logging.getLogger("docapp.archief")

DOC_TYPES = {
    "foto": "Foto",
    "technische_fiche": "Technische fiche",
    "doc": "DoC",
    "cmr": "CMR",
    "zendnota": "Zendnota",
    "factuur": "Factuur",
    "certificaat": "Certificaat",
    "ander": "Ander",
}
DEPARTMENTS = {
    "verkoop": "Verkoop",
    "aankoop": "Aankoop",
    "boekhouding": "Boekhouding",
    "productieplanning": "Productieplanning",
    "vertegenwoordigers": "Vertegenwoordigers",
    "magazijn": "Magazijn",
    "vervoer": "Vervoer",
    "kwaliteit": "Kwaliteit",
}
LINK_KINDS = {"artikel": "Artikel", "klant": "Klant", "leverancier": "Leverancier", "order": "Order", "zending": "Zending"}

# Uitvoerbare bestanden horen niet in het archief.
BLOCKED_EXT = {"exe", "bat", "cmd", "com", "msi", "ps1", "vbs", "js", "jar", "scr", "dll", "lnk", "hta"}
MAX_TEXT = 200_000


class ArchiveError(ValueError):
    pass


def _stem(filename: str) -> str:
    stem = filename.replace("\\", "/").rsplit("/", 1)[-1]
    return (stem.rsplit(".", 1)[0] if "." in stem else stem).strip()


def key_from_name(filename: str, known: dict[str, str] | None) -> str | None:
    """Nummer uit de bestandsnaam zonder extensie (bv. 10234.jpg -> 10234).

    known: gekende nummers (HOOFDLETTERS zonder spaties -> zoals in het ERP). Dan moet de naam een gekend
    nummer zijn, hoofdletters en spaties tellen niet; "sp04160_2.jpg", "10234 (2).jpg" en "10234-achter.jpg"
    vallen terug op het deel voor de _, spatie, ( of -. Zonder known wordt de naam zelf genomen.
    None = geen gekend nummer (dan vraagt de app het aan de gebruiker).
    """
    stem = _stem(filename)
    if not stem:
        return None
    if known is None:
        return stem[:100]
    # De hele naam, dan telkens het deel voor een _, spatie, ( of - (langste eerst).
    cuts = [stem] + [stem[:m.start()] for m in reversed(list(re.finditer(r"[ _(\-]", stem)))]
    for candidate in cuts:
        candidate = re.sub(r"\s+", "", candidate).upper()
        if candidate and candidate in known:
            return known[candidate]
    return None


def suggest_key(filename: str, known: dict[str, str]) -> str | None:
    """Voorstel voor een naam zonder gekend nummer: tikfouten zoals O voor 0 ("pao3090" -> PA03090),
    een dubbele letter ("ZKk0118" -> ZK0118) of tekens te veel aan het einde ("PA0375_")."""
    base = re.sub(r"\s+", "", _stem(filename)).upper()
    if not base:
        return None
    m = re.match(r"([A-Z]+)(.*)", base)
    letters, rest = (m.group(1), m.group(2)) if m else ("", base)
    tries = set()
    for pre in {letters, re.sub(r"(.)\1+", r"\1", letters)}:
        for i in range(len(pre) - 1, max(len(pre) - 3, 0), -1):
            # Een O die eigenlijk een 0 is, aan het einde van de letters.
            if pre[i] == "O":
                tries.add(pre[:i] + "0" * (len(pre) - i) + rest.replace("O", "0"))
        tries.add(pre + rest.replace("O", "0"))
    tries.add(re.sub(r"[^A-Z0-9]+$", "", base))
    hits = sorted(t for t in tries if t and t != base and t in known)
    return known[hits[0]] if len(hits) == 1 else None


def archive_dir() -> Path:
    return Path(get_settings().archive_dir)


def path_for(sha: str) -> Path:
    return archive_dir() / sha[:2] / sha


def check_name(filename: str) -> None:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in BLOCKED_EXT:
        raise ArchiveError(f"{filename}: programma's en scripts kunnen niet in het archief")


def store(content: bytes) -> str:
    """Bewaart de inhoud (als ze er nog niet is) en geeft de SHA-256 terug."""
    sha = hashlib.sha256(content).hexdigest()
    target = path_for(sha)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(content)
        os.replace(tmp, target)
    return sha


def read(sha: str) -> bytes:
    target = path_for(sha)
    if not target.exists():
        raise ArchiveError("Het bestand ontbreekt in de archiefmap")
    return target.read_bytes()


def media_type(filename: str) -> str:
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def extract_text(filename: str, content: bytes) -> str:
    """Tekst om in te zoeken. Gescande PDF's en foto's hebben (nog) geen tekst."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    try:
        if ext == "pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(content))
            text = "\n".join((page.extract_text() or "") for page in reader.pages[:200])
        elif ext == "docx":
            from .ai import _docx_text

            text = _docx_text(content)
        elif ext == "xlsx":
            from .ai import _xlsx_text

            text = _xlsx_text(content)
        elif ext in ("txt", "csv"):
            text = content.decode("utf-8", errors="replace")
        else:
            text = ""
    except Exception as exc:  # een kapot bestand mag het opladen niet tegenhouden
        log.warning("Geen tekst uit %s: %s", filename, exc)
        text = ""
    return text.replace("\x00", "")[:MAX_TEXT]


def audit(db: Session, user: str, action: str, doc_id: int | None = None, detail: str = "") -> None:
    db.add(AuditLog(doc_id=doc_id, user=user, action=action, detail=detail[:2000]))


def add_version(db: Session, doc: ArchiveDoc, filename: str, content: bytes, user: str) -> ArchiveVersion:
    check_name(filename)
    sha = store(content)
    number = (max((v.version for v in doc.versions), default=0)) + 1
    v = ArchiveVersion(version=number, filename=filename, media_type=media_type(filename), size=len(content),
                       sha256=sha, text=extract_text(filename, content), uploaded_by=user)
    doc.versions.insert(0, v)
    doc.updated_at = datetime.now(timezone.utc)
    return v


def new_document(db: Session, filename: str, content: bytes, user: str, doc_type: str, department: str,
                 title: str = "", source_path: str = "", retention_until: date | None = None) -> ArchiveDoc:
    if doc_type not in DOC_TYPES:
        raise ArchiveError(f"Onbekende soort {doc_type}")
    if department and department not in DEPARTMENTS:
        raise ArchiveError(f"Onbekende afdeling {department}")
    doc = ArchiveDoc(title=title or filename.rsplit(".", 1)[0], doc_type=doc_type, department=department,
                     source_path=source_path, retention_until=retention_until, created_by=user, deleted=False)
    db.add(doc)
    add_version(db, doc, filename, content, user)
    db.flush()
    audit(db, user, "opgeladen", doc.id, filename)
    return doc
