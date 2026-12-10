"""AI-taken op de achtergrond: eisen uit een regelgeving halen en leveranciers-DoC's analyseren."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .ai import AiClient, InputFile, RequirementList, SupplierAnalysis
from .models import Question, Regulation, Requirement, SupplierDoc

log = logging.getLogger("docapp.analysis")

# None = handmatige modus (geen API-sleutel): het antwoord komt uit Claude Desktop.
AiFactory = Callable[[], AiClient] | None


def regulation_state(reg: Regulation, today: date | None = None) -> str:
    """Geldt, In overgang of Nog niet, volgens de datums die de gebruiker invulde."""
    today = today or date.today()
    if reg.applies_from and today < reg.applies_from:
        return "Nog niet"
    if reg.transition_end and today < reg.transition_end:
        return "In overgang"
    return "Geldt"


def extract_regulation(factory: sessionmaker, ai_factory: AiFactory, regulation_id: int) -> None:
    with factory() as db:
        reg = db.get(Regulation, regulation_id)
        if reg is None:
            return
        if ai_factory is None:
            reg.status, reg.error = "handmatig", ""
            db.commit()
            return
        reg.status, reg.error = "bezig", ""
        db.commit()
        try:
            result = ai_factory().extract_requirements(
                InputFile(filename=reg.filename, media_type=_media(reg.filename), content=reg.content),
                reg.name,
            )
        except Exception as exc:  # fout tonen in de app, niet stilletjes falen
            log.exception("Regelgeving %s lezen mislukt", regulation_id)
            reg.status, reg.error = "fout", str(exc)
            db.commit()
            return
        apply_requirements(db, reg, result)


def apply_requirements(db: Session, reg: Regulation, result: RequirementList) -> None:
    """Eisen opslaan; een door gebruikers aangepaste ernst blijft behouden voor eisen met dezelfde code."""
    kept = {r.code: (r.severity, r.severity_note) for r in reg.requirements if r.severity_note}
    reg.requirements.clear()
    for d in result.requirements:
        sev, note = kept.get(d.code, (d.severity, ""))
        reg.requirements.append(Requirement(
            code=d.code, title=d.title, text=d.text, citation=d.citation,
            ai_severity=d.severity, severity=sev, severity_note=note,
        ))
    if not reg.reference:
        reg.reference = result.reference
    reg.status = "klaar"
    db.commit()


def _media(filename: str) -> str:
    from .ai import media_type_for

    return media_type_for(filename) or "application/octet-stream"


def active_requirements(db: Session) -> list[dict]:
    """De eisen waaraan een leveranciers-DoC getoetst wordt (geldende regelgevingen en die in overgang)."""
    regs = db.scalars(select(Regulation).where(Regulation.archived.is_(False), Regulation.status == "klaar")).all()
    out = []
    for reg in regs:
        if regulation_state(reg) == "Nog niet":
            continue
        for r in reg.requirements:
            out.append({
                "id": r.id, "regulation": reg.reference or reg.name, "code": r.code,
                "title": r.title, "text": r.text, "severity": r.severity,
            })
    return out


def analyze_document(factory: sessionmaker, ai_factory: AiFactory, doc_id: int) -> None:
    with factory() as db:
        doc = db.get(SupplierDoc, doc_id)
        if doc is None:
            return
        if ai_factory is None:
            doc.status, doc.error = "handmatig", ""
            db.commit()
            return
        doc.status, doc.error = "bezig", ""
        db.commit()
        answers, articles = analysis_inputs(doc)
        files = [InputFile(filename=f.filename, media_type=f.media_type, content=f.content) for f in doc.files]
        try:
            result = ai_factory().analyze_supplier_doc(files, active_requirements(db), answers, articles)
        except Exception as exc:
            log.exception("Analyse van document %s mislukt", doc_id)
            doc.status, doc.error = "fout", str(exc)
            db.commit()
            return
        apply_analysis(db, doc, result)


def analysis_inputs(doc: SupplierDoc) -> tuple[list[dict], list[dict]]:
    answers = [{"topic": q.topic, "question": q.question, "answer": q.answer} for q in doc.questions if q.answer]
    articles = [{"item_num": i.item_num, "description": i.description} for i in doc.dossier.items]
    return answers, articles


def apply_analysis(db: Session, doc: SupplierDoc, result: SupplierAnalysis) -> None:
    doc.analysis = result.model_dump_json()
    doc.analyzed_at = datetime.now(timezone.utc)
    # Beantwoorde vragen blijven; open vragen worden vervangen door de nieuwe.
    for q in [q for q in doc.questions if not q.answer]:
        doc.questions.remove(q)
    for q in result.questions:
        doc.questions.append(Question(topic=q.topic, question=q.question, options=json.dumps(q.options, ensure_ascii=False),
                                      file=q.file[:255], page=max(0, q.page), quote=q.quote))
    doc.status = "klaar"
    db.commit()


def summary(doc: SupplierDoc) -> dict:
    """Overzicht voor het genereren: hoeveel eisen voldaan, voorwaardelijk, niet voldaan; open vragen."""
    counts = {"voldaan": 0, "voorwaardelijk": 0, "niet_voldaan": 0, "niet_van_toepassing": 0}
    missing: list[str] = []
    if doc.analysis:
        data = json.loads(doc.analysis)
        for c in data.get("checks", []):
            counts[c["status"]] = counts.get(c["status"], 0) + 1
        missing = [f["key"] for f in data.get("fields", []) if f["confidence"] == "niet_gevonden"]
    open_questions = sum(1 for q in doc.questions if not q.answer)
    return {
        "checks": counts,
        "open_questions": open_questions,
        "missing_fields": missing,
        "ready": doc.status == "klaar" and counts["niet_voldaan"] == 0 and open_questions == 0,
    }
