"""Bestanden van een netwerkmap in het archief zetten (de bronmap wordt enkel gelezen).

Een bestand dat al overgezet is (zelfde plaats en inhoud) wordt overgeslagen; is het sindsdien
gewijzigd, dan komt er een nieuwe versie bij. Zo kan je de opdracht veilig opnieuw starten.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .archive import BLOCKED_EXT, key_from_name, DEPARTMENTS, DOC_TYPES, LINK_KINDS, ArchiveError, add_version, audit, new_document
from .config import get_settings
from .models import ArchiveDoc, ArchiveLink

SKIP_NAMES = {"thumbs.db", "desktop.ini", ".ds_store"}
IMPORT_USER = "overzetting"


@dataclass
class ImportResult:
    new: int = 0
    versions: int = 0
    unchanged: int = 0
    skipped: list[str] = field(default_factory=list)
    unlinked: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _skip_reason(path: Path, max_bytes: int) -> str | None:
    name = path.name.lower()
    if name in SKIP_NAMES or name.startswith("~$") or name.startswith("."):
        return "systeem- of tijdelijk bestand"
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    if ext in BLOCKED_EXT:
        return "programma of script"
    if path.stat().st_size == 0:
        return "leeg"
    if path.stat().st_size > max_bytes:
        return "te groot"
    return None


def import_folder(factory: sessionmaker, folder: str, doc_type: str, department: str = "",
                  link_kind: str = "", dry_run: bool = False, log=print, link_from: str = "map",
                  known: dict[str, str] | None = None, name_keys: dict[str, str] | None = None) -> ImportResult:
    """link_kind: koppel elk bestand aan een nummer. link_from "map": de naam van zijn eerste submap
    (bv. map per klant); "naam": de bestandsnaam zonder extensie (bv. 10234.jpg = artikel 10234).
    known: gekende nummers (zie key_from_name); een naam die er niet in staat, komt in unlinked, tenzij
    de gebruiker er na de proef een nummer voor koos in name_keys (bestandsnaam -> nummer)."""
    name_keys = name_keys or {}
    if doc_type not in DOC_TYPES:
        raise ArchiveError(f"Onbekende soort {doc_type}; kies uit {', '.join(DOC_TYPES)}")
    if department and department not in DEPARTMENTS:
        raise ArchiveError(f"Onbekende afdeling {department}; kies uit {', '.join(DEPARTMENTS)}")
    if link_kind and link_kind not in LINK_KINDS:
        raise ArchiveError(f"Onbekende koppeling {link_kind}; kies uit {', '.join(LINK_KINDS)}")
    root = Path(folder)
    if not root.is_dir():
        raise ArchiveError(f"Map niet gevonden: {folder}")
    max_bytes = get_settings().archive_max_mb * 1024 * 1024
    result = ImportResult()
    db: Session = factory()
    try:
        pending = 0
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith((".", "~")))
            for name in sorted(filenames):
                path = Path(dirpath) / name
                source = str(path)
                try:
                    reason = _skip_reason(path, max_bytes)
                    if reason:
                        result.skipped.append(f"{source} ({reason})")
                        continue
                    content = path.read_bytes()
                    existing = db.scalar(select(ArchiveDoc).where(ArchiveDoc.source_path == source))
                    if existing is not None:
                        import hashlib

                        if existing.versions and existing.versions[0].sha256 == hashlib.sha256(content).hexdigest():
                            result.unchanged += 1
                            continue
                        if not dry_run:
                            v = add_version(db, existing, name, content, IMPORT_USER)
                            audit(db, IMPORT_USER, "nieuwe versie", existing.id, f"versie {v.version} uit {source}")
                        result.versions += 1
                    else:
                        if not dry_run:
                            doc = new_document(db, name, content, IMPORT_USER, doc_type, department, source_path=source)
                            doc.created_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
                            rel = path.relative_to(root).parts
                            if link_kind and link_from == "naam":
                                key = key_from_name(name, known) or name_keys.get(name)
                                if key:
                                    doc.links.append(ArchiveLink(kind=link_kind, key=key, label=""))
                            elif link_kind and len(rel) > 1:
                                doc.links.append(ArchiveLink(kind=link_kind, key=rel[0][:100], label=""))
                        if link_kind and link_from == "naam" and not (key_from_name(name, known) or name_keys.get(name)):
                            result.unlinked.append(source)
                        result.new += 1
                    pending += 1
                    if pending >= 100 and not dry_run:
                        db.commit()
                        pending = 0
                        log(f"  {result.new} nieuw, {result.versions} nieuwe versies, {result.unchanged} ongewijzigd…")
                except (OSError, ArchiveError) as exc:
                    db.rollback()
                    pending = 0
                    result.errors.append(f"{source}: {exc}")
        if not dry_run:
            db.commit()
    finally:
        db.close()
    return result
