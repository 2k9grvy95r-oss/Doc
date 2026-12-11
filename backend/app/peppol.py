"""Peppol-facturen lezen (UBL 2.1, Peppol BIS Billing 3.0): factuur en creditnota.

Alleen de gegevens die de goedkeuring nodig heeft: leverancier (btw-nummer), nummer, datums,
bedragen, bestelbonnummer, lijnen en de meegestuurde pdf.
"""

from __future__ import annotations

import base64
import binascii
import xml.etree.ElementTree as ET
from datetime import date

from pydantic import BaseModel

CBC = "{urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2}"
CAC = "{urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2}"
MAX_XML = 20 * 1024 * 1024


class PeppolError(ValueError):
    pass


class PeppolLine(BaseModel):
    position: int
    description: str = ""
    seller_item: str = ""
    buyer_item: str = ""
    quantity: float | None = None
    unit: str = ""
    unit_price: float | None = None
    amount: float | None = None
    po_line: int | None = None


class PeppolInvoice(BaseModel):
    doc_type: str = "factuur"  # factuur of creditnota
    number: str = ""
    issue_date: date | None = None
    due_date: date | None = None
    currency: str = "EUR"
    supplier_name: str = ""
    supplier_vat: str = ""
    po_num: str = ""
    payment_ref: str = ""
    total_excl: float | None = None
    total_vat: float | None = None
    total_incl: float | None = None
    lines: list[PeppolLine] = []
    pdf_name: str = ""
    pdf: bytes | None = None


def _text(el: ET.Element | None, path: str) -> str:
    if el is None:
        return ""
    found = el.find(path)
    return (found.text or "").strip() if found is not None and found.text else ""


def _num(value: str) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None


def _date(value: str) -> date | None:
    try:
        return date.fromisoformat(value[:10]) if value else None
    except ValueError:
        return None


def looks_like_ubl(content: bytes) -> bool:
    head = content[:4000]
    return b"<" in head and (b"Invoice" in head or b"CreditNote" in head) and b"oasis" in head


def parse(content: bytes) -> PeppolInvoice:
    if len(content) > MAX_XML:
        raise PeppolError("XML-bestand is te groot")
    if b"<!DOCTYPE" in content[:2000] or b"<!ENTITY" in content:
        raise PeppolError("XML met DOCTYPE of ENTITY wordt niet gelezen")
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise PeppolError(f"Geen geldige XML: {exc}") from exc
    # Soms zit de factuur in een StandardBusinessDocument-envelop.
    if not root.tag.endswith("}Invoice") and not root.tag.endswith("}CreditNote"):
        inner = next((el for el in root.iter() if el.tag.endswith("}Invoice") or el.tag.endswith("}CreditNote")), None)
        if inner is None:
            raise PeppolError("Geen UBL-factuur of creditnota gevonden")
        root = inner
    credit = root.tag.endswith("}CreditNote")
    inv = PeppolInvoice(doc_type="creditnota" if credit else "factuur")
    inv.number = _text(root, f"{CBC}ID")
    inv.issue_date = _date(_text(root, f"{CBC}IssueDate"))
    inv.due_date = _date(_text(root, f"{CBC}DueDate") or _text(root, f"{CAC}PaymentMeans/{CBC}PaymentDueDate"))
    inv.currency = _text(root, f"{CBC}DocumentCurrencyCode") or "EUR"
    inv.po_num = _text(root, f"{CAC}OrderReference/{CBC}ID")
    inv.payment_ref = _text(root, f"{CAC}PaymentMeans/{CBC}PaymentID")

    party = root.find(f"{CAC}AccountingSupplierParty/{CAC}Party")
    inv.supplier_name = (_text(party, f"{CAC}PartyLegalEntity/{CBC}RegistrationName")
                         or _text(party, f"{CAC}PartyName/{CBC}Name"))
    vat = _text(party, f"{CAC}PartyTaxScheme/{CBC}CompanyID")
    if not vat and party is not None:
        endpoint = party.find(f"{CBC}EndpointID")
        # Schema 9925 = Belgisch btw-nummer, 0208 = ondernemingsnummer (KBO).
        if endpoint is not None and endpoint.get("schemeID") in ("9925", "0208"):
            vat = (endpoint.text or "").strip()
    inv.supplier_vat = vat

    totals = root.find(f"{CAC}LegalMonetaryTotal")
    inv.total_excl = _num(_text(totals, f"{CBC}TaxExclusiveAmount"))
    inv.total_incl = _num(_text(totals, f"{CBC}TaxInclusiveAmount"))
    tax = next((t for t in root.findall(f"{CAC}TaxTotal") if t.find(f"{CBC}TaxAmount") is not None), None)
    inv.total_vat = _num(_text(tax, f"{CBC}TaxAmount"))

    line_tag, qty_tag = ("CreditNoteLine", "CreditedQuantity") if credit else ("InvoiceLine", "InvoicedQuantity")
    for i, el in enumerate(root.findall(f"{CAC}{line_tag}"), start=1):
        qty_el = el.find(f"{CBC}{qty_tag}")
        item = el.find(f"{CAC}Item")
        price = _num(_text(el, f"{CAC}Price/{CBC}PriceAmount"))
        base = _num(_text(el, f"{CAC}Price/{CBC}BaseQuantity"))
        if price is not None and base and base not in (0, 1):
            price = price / base  # prijs per BaseQuantity -> per eenheid
        name = _text(item, f"{CBC}Name")
        extra = _text(item, f"{CBC}Description")
        po_line = _text(el, f"{CAC}OrderLineReference/{CBC}LineID")
        inv.lines.append(PeppolLine(
            position=i,
            description=name + (f" - {extra}" if extra and extra != name else ""),
            seller_item=_text(item, f"{CAC}SellersItemIdentification/{CBC}ID"),
            buyer_item=_text(item, f"{CAC}BuyersItemIdentification/{CBC}ID"),
            quantity=_num((qty_el.text or "").strip()) if qty_el is not None and qty_el.text else None,
            unit=qty_el.get("unitCode", "") if qty_el is not None else "",
            unit_price=price,
            amount=_num(_text(el, f"{CBC}LineExtensionAmount")),
            po_line=int(po_line) if po_line.isdigit() else None,
        ))

    for ref in root.findall(f"{CAC}AdditionalDocumentReference"):
        obj = ref.find(f"{CAC}Attachment/{CBC}EmbeddedDocumentBinaryObject")
        if obj is None or not obj.text or "pdf" not in (obj.get("mimeCode") or "").lower():
            continue
        try:
            inv.pdf = base64.b64decode(obj.text, validate=False)
        except (binascii.Error, ValueError):
            continue
        name = obj.get("filename") or f"{inv.number or 'factuur'}.pdf"
        inv.pdf_name = name if name.lower().endswith(".pdf") else name + ".pdf"
        break
    return inv
