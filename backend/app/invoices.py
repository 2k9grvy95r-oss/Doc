"""Aankoopfacturen goedkeuren.

Verloop (zoals afgesproken met de boekhouding):
1. De factuur komt binnen via de facturenmailbox (Peppol-XML, anders pdf) of wordt opgeladen.
2. De leverancier wordt gezocht op btw-nummer in Adequat. Onbekend -> "niet herkend": de inboeker vult aan.
3. Goederen of diensten: zoals ingesteld bij de leverancier, of automatisch: staat er een bestelbon op die
   in Adequat bestaat, dan is het goederen.
4. Goederen: elke lijn wordt vergeleken met de bestelbon (prijs) en het ontvangen aantal. Elk verschil,
   hoe klein ook, wordt gemarkeerd; de goedkeurder kan toch goedkeuren (met opmerking).
5. De goedkeurder van de leverancier (of zijn vervanger tijdens verlof) keurt goed of zet op wacht.
6. Goedgekeurd -> lijst van de inboeker, die in Adequat boekt en het boekingsnummer invult.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import archive
from .erp.base import ErpError, ErpSource
from .models import InvoiceEvent, InvoiceSubstitute, InvoiceSupplier, PurchaseInvoice, PurchaseInvoiceLine, User
from .peppol import PeppolInvoice
from .schemas import PoDetail

log = logging.getLogger("docapp.facturen")

STATUSES = {
    "niet_herkend": "Niet herkend",
    "te_keuren": "Te goedkeuren",
    "op_wacht": "Op wacht",
    "goedgekeurd": "Klaar om in te boeken",
    "ingeboekt": "Ingeboekt",
    "geweigerd": "Geweigerd",
}
OPEN_FOR_APPROVER = ("te_keuren", "op_wacht")
KINDS = ("auto", "goederen", "diensten")
_EPS = 1e-6  # enkel rekenruis; elk echt verschil telt


def now() -> datetime:
    return datetime.now(timezone.utc)


def event(inv: PurchaseInvoice, user: str, action: str, text: str = "") -> None:
    inv.events.append(InvoiceEvent(user=user, action=action, text=text[:4000]))


def setting_for(db: Session, supplier_num: str) -> InvoiceSupplier | None:
    if not supplier_num:
        return None
    return db.scalar(select(InvoiceSupplier).where(InvoiceSupplier.supplier_num == supplier_num))


def _fmt(n: float | None, decimals: int = 4) -> str:
    if n is None:
        return "?"
    text = f"{n:,.{decimals}f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    if decimals > 2:
        text = text.rstrip("0").rstrip(",") if "," in text else text
    return text


def _qty(n: float | None) -> str:
    return _fmt(n, 3)


def _find_po_line(line: PurchaseInvoiceLine, po: PoDetail):
    if line.po_line is not None:
        hit = next((p for p in po.lines if p.line == line.po_line), None)
        if hit:
            return hit
    for key, attr in ((line.item_num, "item_num"), (line.supplier_item_num, "supplier_item_num"),
                      (line.supplier_item_num, "item_num")):
        if key:
            hits = [p for p in po.lines if getattr(p, attr).strip().upper() == key.strip().upper()]
            if len(hits) == 1:
                return hits[0]
    return None


def compare(inv: PurchaseInvoice, po: PoDetail | None) -> None:
    """Vergelijk elke lijn met bestelbon en ontvangst (alleen bij goederen)."""
    for line in inv.lines:
        line.ordered = line.received = line.po_price = None
        line.match, line.match_note = "", ""
        if inv.kind != "goederen":
            continue
        if po is None:
            line.match, line.match_note = "verschil", f"Bestelbon {inv.po_num or '?'} niet gevonden in Adequat"
            continue
        p = _find_po_line(line, po)
        if p is None:
            line.po_num = po.po_num
            line.match, line.match_note = "verschil", "Geen lijn op de bestelbon gevonden"
            continue
        line.po_num, line.po_line = po.po_num, p.line
        line.item_num = line.item_num or p.item_num
        line.ordered, line.received, line.po_price = p.ordered, p.received, p.price
        notes = []
        qty = abs(line.quantity) if line.quantity is not None else None
        if qty is None:
            notes.append("Geen aantal op de factuur")
        elif p.received is None:
            notes.append("Geen ontvangst gevonden")
        elif abs(qty - p.received) > _EPS:
            diff = qty - p.received
            notes.append(f"{_qty(abs(diff))} {'meer' if diff > 0 else 'minder'} gefactureerd dan ontvangen")
        if line.unit_price is None:
            notes.append("Geen prijs op de factuur")
        elif p.price is None:
            notes.append("Geen prijs op de bestelbon")
        elif abs(line.unit_price - p.price) > _EPS:
            diff = line.unit_price - p.price
            notes.append(f"Prijs € {_fmt(abs(diff))} {'hoger' if diff > 0 else 'lager'} dan bestelbon")
        line.match = "verschil" if notes else "ok"
        line.match_note = "; ".join(notes)


def classify(db: Session, erp: ErpSource, inv: PurchaseInvoice) -> None:
    """Bepaal goederen/diensten en vergelijk de lijnen. Zonder leverancier: niet herkend."""
    po = None
    inv.po_num, inv.supplier_num = inv.po_num or "", inv.supplier_num or ""
    if inv.po_num.strip():
        try:
            po = erp.purchase_order(inv.po_num.strip())
        except ErpError as exc:
            log.warning("Bestelbon %s niet opgehaald: %s", inv.po_num, exc)
        if po and inv.supplier_num and po.supplier_num and po.supplier_num != inv.supplier_num:
            po = None  # bestelbon van een andere leverancier
    setting = setting_for(db, inv.supplier_num)
    kind = setting.kind if setting and setting.kind in ("goederen", "diensten") else "auto"
    inv.kind = kind if kind != "auto" else ("goederen" if po else "diensten")
    compare(inv, po)
    if inv.doc_type == "creditnota":  # een creditnota vergelijken we niet met bestelbon en ontvangst
        for line in inv.lines:
            line.match, line.match_note = "", ""
    if inv.status == "niet_herkend" and inv.supplier_num:
        inv.status = "te_keuren"
    if not inv.supplier_num and inv.status == "te_keuren":
        inv.status = "niet_herkend"


def find_duplicate(db: Session, supplier_num: str, number: str, doc_type: str) -> PurchaseInvoice | None:
    if not supplier_num or not number:
        return None
    return db.scalar(select(PurchaseInvoice).where(
        PurchaseInvoice.supplier_num == supplier_num, PurchaseInvoice.invoice_number == number,
        PurchaseInvoice.doc_type == doc_type, PurchaseInvoice.status != "geweigerd"))


def create(db: Session, erp: ErpSource, user: str, parsed: PeppolInvoice | None, *, pdf: bytes | None = None,
           pdf_name: str = "", xml: bytes | None = None, mail_id: str = "", mail_from: str = "",
           mail_subject: str = "", received_at: datetime | None = None) -> PurchaseInvoice | None:
    """Maak een factuur. Geeft None als dezelfde factuur van dezelfde leverancier er al is."""
    inv = PurchaseInvoice(source="peppol" if parsed else "pdf", doc_type="factuur", supplier_num="", supplier_name="",
                          supplier_vat="", invoice_number="", po_num="", payment_ref="", kind="diensten", remark="",
                          currency="EUR", approved_by="", hold_by="", booking_number="", booked_by="", pdf_sha="",
                          pdf_name="", xml_sha="", ai_status="", ai_note="", mail_id=mail_id, mail_from=mail_from[:255],
                          mail_subject=mail_subject[:500], received_at=received_at or now(), status="niet_herkend")
    if parsed:
        inv.doc_type = parsed.doc_type
        inv.invoice_number = parsed.number[:100]
        inv.invoice_date, inv.due_date = parsed.issue_date, parsed.due_date
        inv.currency = (parsed.currency or "EUR")[:3]
        inv.total_excl, inv.total_vat, inv.total_incl = parsed.total_excl, parsed.total_vat, parsed.total_incl
        inv.po_num = parsed.po_num[:50]
        inv.payment_ref = parsed.payment_ref[:100]
        inv.supplier_vat = parsed.supplier_vat[:40]
        inv.supplier_name = parsed.supplier_name[:255]
        try:
            supplier = erp.supplier_by_vat(parsed.supplier_vat) if parsed.supplier_vat else None
        except ErpError as exc:
            log.warning("Leverancier op btw-nummer niet opgezocht: %s", exc)
            supplier = None
        if supplier:
            inv.supplier_num, inv.supplier_name = supplier.supplier_num, supplier.name or inv.supplier_name
        if find_duplicate(db, inv.supplier_num, inv.invoice_number, inv.doc_type):
            return None
        for ln in parsed.lines:
            inv.lines.append(PurchaseInvoiceLine(
                position=ln.position, description=ln.description, item_num=ln.buyer_item[:50],
                supplier_item_num=ln.seller_item[:100], quantity=ln.quantity, unit=ln.unit[:20],
                unit_price=ln.unit_price, amount=ln.amount, po_line=ln.po_line))
        if not pdf and parsed.pdf:
            pdf, pdf_name = parsed.pdf, parsed.pdf_name
    if xml:
        inv.xml_sha = archive.store(xml)
    if pdf:
        inv.pdf_sha = archive.store(pdf)
        inv.pdf_name = (pdf_name or f"{inv.invoice_number or 'factuur'}.pdf")[:255]
    if not parsed and pdf:
        from .ai import manual_mode

        inv.ai_status = "handmatig" if manual_mode() else "nieuw"
    db.add(inv)
    classify(db, erp, inv)
    event(inv, user, "binnengekomen", mail_subject or pdf_name or "")
    db.flush()
    return inv


# ---------- wie mag wat ----------


def substitutes_today(db: Session, user_id: int, day: date | None = None) -> list[int]:
    """De goedkeurders die deze gebruiker vandaag vervangt."""
    day = day or date.today()
    rows = db.scalars(select(InvoiceSubstitute).where(
        InvoiceSubstitute.substitute_id == user_id, InvoiceSubstitute.date_from <= day,
        InvoiceSubstitute.date_to >= day))
    return [r.approver_id for r in rows]


def active_substitute(db: Session, approver_id: int, day: date | None = None) -> InvoiceSubstitute | None:
    day = day or date.today()
    return db.scalar(select(InvoiceSubstitute).where(
        InvoiceSubstitute.approver_id == approver_id, InvoiceSubstitute.date_from <= day,
        InvoiceSubstitute.date_to >= day).order_by(InvoiceSubstitute.id.desc()))


def approver_id_of(db: Session, inv: PurchaseInvoice) -> int | None:
    s = setting_for(db, inv.supplier_num)
    return s.approver_id if s else None


def approvers_for(db: Session, user: User) -> set[int]:
    """Voor wie deze gebruiker facturen goedkeurt: zichzelf en wie hij vandaag vervangt."""
    return {user.id, *substitutes_today(db, user.id)}


def can_approve(db: Session, user: User, inv: PurchaseInvoice) -> bool:
    if inv.status not in OPEN_FOR_APPROVER:
        return False
    approver = approver_id_of(db, inv)
    return user.is_admin or (approver is not None and approver in approvers_for(db, user))


def open_for(db: Session, user: User) -> list[PurchaseInvoice]:
    ids = approvers_for(db, user)
    nums = [s.supplier_num for s in db.scalars(select(InvoiceSupplier).where(InvoiceSupplier.approver_id.in_(ids)))]
    if not nums:
        return []
    return list(db.scalars(select(PurchaseInvoice).where(
        PurchaseInvoice.status.in_(OPEN_FOR_APPROVER), PurchaseInvoice.supplier_num.in_(nums))
        .order_by(PurchaseInvoice.received_at)))


def search_filter(q: str):
    like = f"%{q.strip()}%"
    return or_(PurchaseInvoice.invoice_number.ilike(like), PurchaseInvoice.supplier_name.ilike(like),
               PurchaseInvoice.supplier_num == q.strip(), PurchaseInvoice.booking_number == q.strip(),
               PurchaseInvoice.po_num == q.strip())


# ---------- pdf-facturen laten lezen door de AI ----------


def _iso(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip()[:10]) if value and value.strip() else None
    except ValueError:
        return None


def apply_extraction(db: Session, erp: ErpSource, inv: PurchaseInvoice, ex, user: str) -> None:
    """Zet wat de AI las op de factuur. Ze blijft bij "niet herkend" tot de inboeker bevestigt."""
    doubts = list(ex.doubts)
    if not ex.is_invoice:
        doubts.insert(0, "Dit lijkt geen factuur of creditnota")
    inv.doc_type = ex.doc_type
    inv.invoice_number = ex.invoice_number.strip()[:100]
    inv.invoice_date, inv.due_date = _iso(ex.invoice_date), _iso(ex.due_date)
    inv.currency = (ex.currency.strip() or "EUR")[:3].upper()
    inv.po_num = ex.po_num.strip()[:50]
    inv.payment_ref = ex.payment_ref.strip()[:100]
    inv.total_excl, inv.total_vat, inv.total_incl = ex.total_excl, ex.total_vat, ex.total_incl
    inv.supplier_vat = ex.supplier_vat.strip()[:40]
    inv.supplier_name = ex.supplier_name.strip()[:255]
    inv.supplier_num = ""
    try:
        supplier = erp.supplier_by_vat(inv.supplier_vat) if inv.supplier_vat else None
    except ErpError as exc:
        log.warning("Leverancier op btw-nummer niet opgezocht: %s", exc)
        supplier = None
    if supplier:
        inv.supplier_num, inv.supplier_name = supplier.supplier_num, supplier.name or inv.supplier_name
    else:
        doubts.append(f"Leverancier met btw-nummer {inv.supplier_vat or '?'} niet gevonden in Adequat")
    inv.lines.clear()
    db.flush()
    for i, ln in enumerate(ex.lines, start=1):
        inv.lines.append(PurchaseInvoiceLine(
            position=i, description=ln.description, item_num=ln.buyer_item.strip()[:50],
            supplier_item_num=ln.supplier_item.strip()[:100], quantity=ln.quantity, unit=ln.unit.strip()[:20],
            unit_price=ln.unit_price, amount=ln.amount, po_line=ln.po_line, project=""))
    amounts = [ln.amount for ln in ex.lines if ln.amount is not None]
    if amounts and inv.total_excl is not None and abs(sum(amounts) - inv.total_excl) > 0.011:
        doubts.append(f"Som van de lijnen ({sum(amounts):.2f}) verschilt van het totaal excl. btw ({inv.total_excl:.2f})")
    dup = find_duplicate(db, inv.supplier_num, inv.invoice_number, inv.doc_type)
    if dup is not None and dup.id != inv.id:
        doubts.append(f"Mogelijk dubbel: dezelfde factuur staat er al (nummer {dup.id})")
    classify(db, erp, inv)
    inv.status = "niet_herkend"  # de inboeker bevestigt eerst (testfase)
    inv.ai_status, inv.ai_note = "klaar", "\n".join(doubts)
    event(inv, user, "gelezen door AI", f"{len(ex.lines)} lijn(en), {len(doubts)} twijfel(s)")


def read_with_ai(db: Session, erp: ErpSource, ai, inv: PurchaseInvoice) -> None:
    """Met API-sleutel: meteen laten lezen. Fouten komen in ai_note, de factuur blijft staan."""
    from .ai import AiError, InputFile

    if not inv.pdf_sha:
        return
    inv.ai_status = "bezig"
    db.commit()
    try:
        ex = ai.read_invoice(InputFile(filename=inv.pdf_name or "factuur.pdf", media_type="application/pdf",
                                       content=archive.read(inv.pdf_sha)))
    except (AiError, archive.ArchiveError) as exc:
        inv.ai_status, inv.ai_note = "fout", str(exc)
        db.commit()
        return
    apply_extraction(db, erp, inv, ex, "AI")
    db.commit()


def read_in_background(session_factory, erp_factory, ai_factory, invoice_id: int) -> None:
    with session_factory() as db:
        inv = db.get(PurchaseInvoice, invoice_id)
        if inv is not None:
            try:
                read_with_ai(db, erp_factory(), ai_factory(), inv)
            except Exception as exc:  # de factuur mag niet blijven hangen op "bezig"
                log.exception("Factuur %s lezen mislukt", invoice_id)
                db.rollback()
                inv = db.get(PurchaseInvoice, invoice_id)
                if inv is not None:
                    inv.ai_status, inv.ai_note = "fout", str(exc)[:2000]
                    db.commit()


# ---------- na inboeken: in het documentenarchief ----------


def _n(v: float | None) -> str:
    return "" if v is None else f"{v:.4f}".rstrip("0").rstrip(".").replace(".", ",")


def archive_note(inv: PurchaseInvoice) -> str:
    """Alle factuurgegevens als tekst, zodat het archief erop kan zoeken."""
    kind = "Creditnota" if inv.doc_type == "creditnota" else "Factuur"
    head = [
        f"{kind} {inv.invoice_number} van {inv.supplier_name} (leverancier {inv.supplier_num}, btw {inv.supplier_vat})",
        f"Factuurdatum {inv.invoice_date or '-'}, vervaldatum {inv.due_date or '-'}",
        f"Bedrag excl. btw {_n(inv.total_excl)} {inv.currency}, btw {_n(inv.total_vat)}, incl. btw {_n(inv.total_incl)}",
        f"Bestelbon {inv.po_num or '-'}, {inv.kind}, mededeling {inv.payment_ref or '-'}",
        f"Goedgekeurd door {inv.approved_by or '-'}, ingeboekt door {inv.booked_by} met boekingsnummer {inv.booking_number}",
    ]
    if inv.remark:
        head.append(f"Opmerking: {inv.remark}")
    lines = []
    for x in inv.lines:
        parts = [f"{x.position}.", x.item_num, x.supplier_item_num, x.description,
                 f"aantal {_n(x.quantity)} {x.unit}".strip(), f"prijs {_n(x.unit_price)}", f"bedrag {_n(x.amount)}"]
        if x.project:
            parts.append(f"project {x.project}")
        lines.append(" ".join(p for p in parts if p))
    return "\n".join(head + ["Lijnen:"] + lines)[:5000]


def archive_invoice(db: Session, inv: PurchaseInvoice, user: str) -> None:
    """Zet de ingeboekte factuur (pdf, anders de Peppol-XML) in het archief, gekoppeld aan leverancier,
    bestelbon en artikels. Lukt dat niet, dan blijft de factuur gewoon ingeboekt."""
    from .models import ArchiveDoc, ArchiveLink

    sha, name = (inv.pdf_sha, inv.pdf_name or "factuur.pdf") if inv.pdf_sha else (inv.xml_sha, f"{inv.invoice_number or 'factuur'}.xml")
    if not sha:
        return
    try:
        content = archive.read(sha)
        kind = "Creditnota" if inv.doc_type == "creditnota" else "Factuur"
        doc = inv.archive_doc_id and db.get(ArchiveDoc, inv.archive_doc_id)
        if not doc:
            doc = archive.new_document(db, name, content, user, "factuur", "boekhouding",
                                       title=f"{kind} {inv.supplier_name} {inv.invoice_number}".strip()[:500])
        doc.note = archive_note(inv)
        wanted = {("leverancier", inv.supplier_num): inv.supplier_name}
        if inv.po_num:
            wanted[("order", inv.po_num)] = f"Bestelbon {inv.po_num}"
        for x in inv.lines:
            if x.item_num:
                wanted.setdefault(("artikel", x.item_num[:100]), x.description[:255])
        have = {(lk.kind, lk.key) for lk in doc.links}
        for (k, key), label in wanted.items():
            if key and (k, key) not in have:
                doc.links.append(ArchiveLink(kind=k, key=key, label=(label or "")[:255]))
        db.flush()
        inv.archive_doc_id = doc.id
        event(inv, user, "in archief", f"document {doc.id}")
    except archive.ArchiveError as exc:
        log.warning("Factuur %s niet in het archief gezet: %s", inv.id, exc)
        event(inv, user, "niet in archief", str(exc))
