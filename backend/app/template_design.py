"""Sjabloonmaker: een ontwerp (blokken met velden) omzetten naar een Word-sjabloon per taal.

Een ontwerp is JSON met een lijst blokken. Tekst bevat velden als {{veld}}, en **vet** of
*cursief* voor een deel van de tekst. Bij "In gebruik nemen" wordt per taal een gewoon
docxtpl-sjabloon gemaakt; dat bestand kan nog altijd in Word verder aangepast worden.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
import re
from pathlib import Path
from typing import Literal

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from pydantic import BaseModel, Field, field_validator

LANGS = ("nl", "fr", "en")

# Velden die de gebruiker kan slepen. per_lang: in het sjabloon wordt het veld_nl/_fr/_en.
FIELD_GROUPS: list[dict] = [
    {"name": "Artikel (ERP)", "source": "erp", "fields": [
        {"key": "product_reference", "label": {"nl": "Artikelnummer", "fr": "Numéro d'article", "en": "Item number"}},
        {"key": "product_description", "per_lang": True,
         "label": {"nl": "Omschrijving", "fr": "Description", "en": "Description"}},
        {"key": "product_description2", "per_lang": True,
         "label": {"nl": "Omschrijving 2", "fr": "Description 2", "en": "Description 2"}},
        {"key": "weight", "label": {"nl": "Gewicht", "fr": "Poids", "en": "Weight"}},
        {"key": "stock_unit_name", "per_lang": True,
         "label": {"nl": "Voorraadeenheid", "fr": "Unité de stock", "en": "Stock unit"}},
    ]},
    {"name": "Verpakking (ERP)", "source": "erp", "fields": [
        {"key": "package_qty", "label": {"nl": "Aantal per verpakking", "fr": "Quantité par emballage",
                                         "en": "Quantity per package"}},
        {"key": "package_unit_name", "per_lang": True,
         "label": {"nl": "Verpakkingseenheid", "fr": "Unité d'emballage", "en": "Package unit"}},
        {"key": "package_weight", "label": {"nl": "Gewicht per verpakking", "fr": "Poids par emballage",
                                            "en": "Weight per package"}},
    ]},
    {"name": "Leveranciers-DoC", "source": "supplier", "fields": [
        {"key": "material_type", "label": {"nl": "Materiaalsoort", "fr": "Type de matériau", "en": "Material type"}},
        {"key": "intended_food_types", "label": {"nl": "Voedingsmiddelen", "fr": "Denrées alimentaires",
                                                 "en": "Food types"}},
        {"key": "intended_contact_conditions", "label": {"nl": "Contactvoorwaarden", "fr": "Conditions de contact",
                                                         "en": "Contact conditions"}},
        {"key": "contact_restrictions", "label": {"nl": "Beperkingen", "fr": "Restrictions", "en": "Restrictions"}},
        {"key": "food_simulants", "label": {"nl": "Voedselsimulanten", "fr": "Simulants", "en": "Food simulants"}},
        {"key": "time_conditions", "label": {"nl": "Tijd", "fr": "Durée", "en": "Time"}},
        {"key": "temperature_conditions", "label": {"nl": "Temperatuur", "fr": "Température", "en": "Temperature"}},
        {"key": "overall_migration_result", "label": {"nl": "Globale migratie", "fr": "Migration globale",
                                                      "en": "Overall migration"}},
        {"key": "specific_migration_results", "label": {"nl": "Specifieke migratie", "fr": "Migration spécifique",
                                                        "en": "Specific migration"}},
        {"key": "surface_area_ratio", "label": {"nl": "Oppervlakte/volume", "fr": "Surface/volume",
                                                "en": "Surface/volume"}},
        {"key": "dual_use_additives", "label": {"nl": "Dual use additieven", "fr": "Additifs à double usage",
                                                "en": "Dual use additives"}},
        {"key": "heavy_metals_compliance", "label": {"nl": "Zware metalen", "fr": "Métaux lourds",
                                                     "en": "Heavy metals"}},
        {"key": "pfas", "label": {"nl": "PFAS", "fr": "PFAS", "en": "PFAS"}},
        {"key": "bpa_declaration", "label": {"nl": "Bisfenolen", "fr": "Bisphénols", "en": "Bisphenols"}},
        {"key": "nias_information", "label": {"nl": "NIAS", "fr": "NIAS", "en": "NIAS"}},
    ]},
    {"name": "Algemeen", "source": "general", "fields": [
        {"key": "date_of_issue", "label": {"nl": "Datum", "fr": "Date", "en": "Date"}},
        {"key": "version", "label": {"nl": "Versie", "fr": "Version", "en": "Version"}},
        {"key": "name_generator", "label": {"nl": "Opgesteld door", "fr": "Établi par", "en": "Prepared by"}},
    ]},
]
FIELDS = {f["key"]: f for g in FIELD_GROUPS for f in g["fields"]}

TOKEN = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}")
HEX = re.compile(r"^#?[0-9a-fA-F]{6}$")


class Style(BaseModel):
    bold: bool = False
    italic: bool = False
    underline: bool = False
    size: float | None = Field(None, ge=6, le=72)
    color: str | None = None
    background: str | None = None
    align: Literal["left", "center", "right", "justify"] | None = None
    font: str | None = Field(None, max_length=60)

    @field_validator("color", "background")
    @classmethod
    def _hex(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        if not HEX.match(v):
            raise ValueError("kleur moet #RRGGBB zijn")
        return v.lstrip("#").upper()


Text = dict[str, str]


class Row(BaseModel):
    label: Text = {}
    value: Text = {}


class Block(BaseModel):
    id: str = Field(max_length=40)
    type: Literal["text", "fields", "specs", "legal", "image", "pagebreak", "spacer", "supplier"]
    slot: str = Field("", max_length=80)  # supplier: naam van het leveranciersblok
    text: Text = {}
    style: Style = Style()
    rows: list[Row] = []  # fields; bij specs: extra rijen onder de lijst
    header: Row | None = None  # specs/legal: kopregel
    label_width: int = Field(35, ge=10, le=90)
    borders: bool = True
    label_bold: bool = False
    label_background: str | None = None
    value_mode: Literal["lang", "all"] = "lang"  # specs: waarde in de taal, of alle talen samen
    image: str | None = None  # data:image/png;base64,...
    width_mm: float = Field(40, ge=5, le=180)

    @field_validator("label_background")
    @classmethod
    def _hex(cls, v: str | None) -> str | None:
        return Style._hex(v)


class Design(BaseModel):
    font: str = "Calibri"
    size: float = Field(11, ge=6, le=36)
    margin_mm: float = Field(20, ge=5, le=50)
    header_image: str | None = None
    header_width_mm: float = Field(60, ge=5, le=180)
    header_align: Literal["left", "center", "right"] = "center"
    footer: Text = {}
    page_numbers: bool = True
    blocks: list[Block] = []


DEFAULT_DESIGN_PATH = Path(__file__).with_name("default_design.json")


def default_design() -> Design:
    return Design.model_validate_json(DEFAULT_DESIGN_PATH.read_text(encoding="utf-8"))


class DesignInvalid(ValueError):
    pass


def unknown_fields(design: Design) -> list[str]:
    """Velden in de tekst die de app niet kent (bv. met de hand getypt)."""
    found: set[str] = set()

    def scan(t: Text) -> None:
        for v in t.values():
            found.update(TOKEN.findall(v or ""))

    scan(design.footer)
    for b in design.blocks:
        scan(b.text)
        for r in [*b.rows, *([b.header] if b.header else [])]:
            scan(r.label)
            scan(r.value)
    return sorted(found - set(FIELDS))


# ---------- naar Word ----------

def _jinja_escape(text: str) -> str:
    """Gewone tekst mag geen jinja-code worden: { en } worden letterlijk uitgeschreven."""
    return "".join("{{ '" + c + "' }}" if c in "{}" else c for c in text)


def _token(key: str, lang: str) -> str:
    field = FIELDS.get(key)
    name = f"{key}_{lang}" if field and field.get("per_lang") else key
    return "{{ " + name + " }}"


INLINE = re.compile(r"(\*\*.+?\*\*|\*.+?\*|\{\{\s*[a-z0-9_]+\s*\}\})")


def _runs(text: str, lang: str):
    """Splitst tekst in (tekst, vet, cursief); velden worden jinja-invulplekken."""
    for part in INLINE.split(text):
        if not part:
            continue
        bold = italic = False
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            part, bold = part[2:-2], True
        elif part.startswith("*") and part.endswith("*") and len(part) > 2 and not part.startswith("{{"):
            part, italic = part[1:-1], True
        pieces = TOKEN.split(part)
        # TOKEN.split geeft afwisselend tekst en veldnaam
        for i, piece in enumerate(pieces):
            if not piece:
                continue
            yield (_token(piece, lang) if i % 2 else _jinja_escape(piece)), bold, italic


def _style_run(run, style: Style, bold: bool = False, italic: bool = False) -> None:
    run.bold = style.bold or bold or None
    run.italic = style.italic or italic or None
    run.underline = style.underline or None
    if style.size:
        run.font.size = Pt(style.size)
    if style.color:
        run.font.color.rgb = RGBColor.from_string(style.color)
    if style.font:
        run.font.name = style.font


ALIGN = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
         "right": WD_ALIGN_PARAGRAPH.RIGHT, "justify": WD_ALIGN_PARAGRAPH.JUSTIFY}


def _shade(element_pr, color: str) -> None:
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    element_pr.append(shd)


def _write(paragraph, text: str, lang: str, style: Style) -> None:
    if style.align:
        paragraph.alignment = ALIGN[style.align]
    if style.background:
        _shade(paragraph._p.get_or_add_pPr(), style.background)
    for chunk, bold, italic in _runs(text, lang):
        _style_run(paragraph.add_run(chunk), style, bold, italic)


def _paragraphs(container, text: str, lang: str, style: Style, first=None) -> None:
    lines = text.split("\n") if text else [""]
    for i, line in enumerate(lines):
        p = first if (i == 0 and first is not None) else container.add_paragraph()
        _write(p, line, lang, style)


def _image(data_url: str) -> io.BytesIO:
    try:
        b64 = data_url.split(",", 1)[1] if data_url.startswith("data:") else data_url
        return io.BytesIO(base64.b64decode(b64, validate=True))
    except (binascii.Error, IndexError) as exc:
        raise DesignInvalid("Een afbeelding in het ontwerp is beschadigd.") from exc


def _table_borders(table, on: bool) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single" if on else "nil")
        if on:
            el.set(qn("w:sz"), "4")
            el.set(qn("w:color"), "B9C0CC")
        borders.append(el)
    tbl_pr.append(borders)


def _cell(cell, text: str, lang: str, style: Style, background: str | None = None) -> None:
    if background:
        _shade(cell._tc.get_or_add_tcPr(), background)
    _paragraphs(cell, text, lang, style, first=cell.paragraphs[0])


def _new_table(doc, b: Block, usable_mm: float):
    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _table_borders(table, b.borders)
    widths = (Mm(usable_mm * b.label_width / 100), Mm(usable_mm * (100 - b.label_width) / 100))
    for col, width in zip(table.columns, widths):
        col.width = width
    return table, widths


def _add_row(table, widths, cells: list[tuple[str, Style, str | None]], lang: str) -> None:
    row = table.add_row()
    for cell, width, (text, style, bg) in zip(row.cells, widths, cells):
        cell.width = width
        _cell(cell, text, lang, style, bg)


def _loop_table(doc, b: Block, lang: str, usable_mm: float, loop: str, label: str, value: str) -> None:
    table, widths = _new_table(doc, b, usable_mm)
    label_style = b.style.model_copy(update={"bold": b.style.bold or b.label_bold})
    if b.header and (b.header.label.get(lang) or b.header.value.get(lang)):
        head = b.style.model_copy(update={"bold": True})
        _add_row(table, widths, [(b.header.label.get(lang, ""), head, b.label_background),
                                 (b.header.value.get(lang, ""), head, b.label_background)], lang)
    # docxtpl: de rijen met {%tr %} verdwijnen, de rij ertussen wordt herhaald.
    for row in (["{%tr for item in " + loop + " %}", ""], ["{{ " + label + " }}", "{{ " + value + " }}"],
                ["{%tr endfor %}", ""]):
        r = table.add_row()
        for cell, width, text, st, bg in zip(r.cells, widths, row, (label_style, b.style),
                                             (b.label_background, None)):
            cell.width = width
            if bg and row[1]:
                _shade(cell._tc.get_or_add_tcPr(), bg)
            _style_run(cell.paragraphs[0].add_run(text), st)
    for extra in b.rows:
        _add_row(table, widths, [(extra.label.get(lang, ""), label_style, b.label_background),
                                 (extra.value.get(lang, ""), b.style, None)], lang)


def _field(name: str) -> OxmlElement:
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), name)
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    return fld


PAGE_WORDS = {"nl": ("Pagina", "van"), "fr": ("Page", "de"), "en": ("Page", "of")}


def build_docx(design: Design, lang: str) -> bytes:
    if lang not in LANGS:
        raise DesignInvalid("Taal moet nl, fr of en zijn")
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = design.font
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), design.font)
    normal.font.size = Pt(design.size)
    normal.paragraph_format.space_after = Pt(6)
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, side, Mm(design.margin_mm))
    usable = 210 - 2 * design.margin_mm

    if design.header_image:
        p = section.header.paragraphs[0]
        p.alignment = ALIGN[design.header_align]
        p.add_run().add_picture(_image(design.header_image), width=Mm(design.header_width_mm))
    small = Style(size=8, align="center")
    footer = design.footer.get(lang, "")
    if footer:
        _paragraphs(section.footer, footer, lang, small, first=section.footer.paragraphs[0])
    if design.page_numbers:
        p = section.footer.add_paragraph() if footer else section.footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        word, of = PAGE_WORDS[lang]
        _style_run(p.add_run(f"{word} "), small)
        p._p.append(_field("PAGE"))
        _style_run(p.add_run(f" {of} "), small)
        p._p.append(_field("NUMPAGES"))

    # Het standaard document begint met een lege alinea; die gebruiken we voor het eerste blok.
    first = doc.paragraphs[0] if doc.paragraphs else None

    def para():
        nonlocal first
        if first is not None:
            p, first = first, None
            return p
        return doc.add_paragraph()

    for b in design.blocks:
        if b.type == "text":
            _paragraphs(doc, b.text.get(lang, ""), lang, b.style, first=para())
        elif b.type == "spacer":
            para()
        elif b.type == "pagebreak":
            para().add_run().add_break(WD_BREAK.PAGE)
        elif b.type == "image":
            if b.image:
                p = para()
                if b.style.align:
                    p.alignment = ALIGN[b.style.align]
                p.add_run().add_picture(_image(b.image), width=Mm(b.width_mm))
        elif b.type == "fields":
            table, widths = _new_table(doc, b, usable)
            label_style = b.style.model_copy(update={"bold": b.style.bold or b.label_bold})
            for r in b.rows:
                _add_row(table, widths, [(r.label.get(lang, ""), label_style, b.label_background),
                                         (r.value.get(lang, ""), b.style, None)], lang)
            para()  # ruimte na de tabel
        elif b.type == "specs":
            value = "item.value_all" if b.value_mode == "all" else f"item.value_{lang}"
            _loop_table(doc, b, lang, usable, "article.specs", f"item.label_{lang}", value)
            para()
        elif b.type == "supplier":
            # Leveranciersblok: tekst of uitsnede die per dossier aangeduid werd.
            from .blocks import slot_key

            if not b.slot.strip():
                raise DesignInvalid("Een leveranciersblok heeft nog geen naam")
            # {{p }}: de hele alinea wordt vervangen door de tekst en afbeeldingen van het blok.
            para().add_run("{{p " + slot_key(b.slot or "") + " }}")
        elif b.type == "legal":
            _loop_table(doc, b, lang, usable, "legal_references", "item.reference", "item.description")
            para()

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def parse_design(raw: str | dict | None) -> Design:
    if raw is None:
        return default_design()
    if isinstance(raw, str):
        raw = json.loads(raw)
    return Design.model_validate(raw)
