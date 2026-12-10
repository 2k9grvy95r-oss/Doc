"""Word-sjablonen (docxtpl) invullen met ERP-gegevens.

Een sjabloon is een gewoon Word-bestand met invulplekken zoals {{ product_reference }}
en een herhalende tabelrij {%tr for item in article.specs %} ... {%tr endfor %}.
Gebruikers passen de opmaak zelf aan in Word en laden het bestand opnieuw op.

Velden van de conformiteitsverklaring (materiaal, migratie, ...) komen later uit de
leveranciers-DoC. Tot dan blijft zo'n veld zichtbaar als [veldnaam] in het document,
zodat niets stilletjes leeg blijft.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date

from docx.opc.exceptions import PackageNotFoundError
from docxtpl import DocxTemplate
from jinja2 import Environment, TemplateError, Undefined

from .schemas import ArticleDetail

LANGUAGES = ("nl", "fr", "en")

# Velden die de app nu al invult (per taal met achtervoegsel _nl/_fr/_en).
ERP_FIELDS = {
    "product_reference", "date_of_issue", "article", "weight", "package_qty", "package_weight",
    "version", "name_generator",
    *(f"{name}_{lang}" for lang in LANGUAGES for name in (
        "product_description", "product_description2", "stock_unit_name", "package_unit_name")),
}

# Velden die later uit de leveranciers-DoC komen.
SUPPLIER_FIELDS = {
    "material_type", "legal_references", "intended_food_types", "intended_contact_conditions",
    "contact_restrictions", "food_simulants", "time_conditions", "temperature_conditions",
    "overall_migration_result", "specific_migration_results", "surface_area_ratio",
    "dual_use_additives", "heavy_metals_compliance", "pfas", "bpa_declaration", "nias_information",
}

KNOWN_FIELDS = ERP_FIELDS | SUPPLIER_FIELDS


class TemplateInvalid(ValueError):
    """Het bestand is geen bruikbaar Word-sjabloon."""


class _Marker(Undefined):
    """Een veld zonder waarde verschijnt als [veldnaam] in plaats van leeg te blijven."""

    def __str__(self) -> str:
        return f"[{self._undefined_name}]"

    def __iter__(self):
        return iter(())


def _load(content: bytes) -> DocxTemplate:
    try:
        tpl = DocxTemplate(io.BytesIO(content))
        tpl.init_docx()  # opent het bestand meteen, zodat een kapot bestand hier al faalt
        return tpl
    except (PackageNotFoundError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        raise TemplateInvalid("Dit is geen geldig Word-bestand (.docx).") from exc


def check_template(content: bytes) -> dict:
    """Geeft de gebruikte velden terug, en welke de app niet kent (waarschijnlijk een tikfout).

    Velden die met blok_ beginnen zijn leveranciersblokken (aangeduid in het dossier).
    """
    tpl = _load(content)
    try:
        used = set(tpl.get_undeclared_template_variables(Environment()))
    except TemplateError as exc:
        raise TemplateInvalid(f"Fout in een invulplek van het sjabloon: {exc.message}") from exc
    return {"fields": sorted(used), "unknown": sorted(u for u in used - KNOWN_FIELDS if not u.startswith("blok_"))}


def _number(value: float | None, lang: str) -> str:
    if value is None:
        return ""
    text = f"{value:,.3f}".rstrip("0").rstrip(".")
    if lang in ("nl", "fr"):
        text = text.replace(",", " ").replace(".", ",")
    return text


def build_context(article: ArticleDetail, lang: str, user_name: str, today: date | None = None) -> dict:
    today = today or date.today()
    ctx: dict = {
        "product_reference": article.item_num,
        "date_of_issue": today.strftime("%d/%m/%Y"),
        "weight": _number(article.weight, lang),
        "version": "1",
        "name_generator": user_name,
    }
    for code in LANGUAGES:
        ctx[f"product_description_{code}"] = article.descriptions.get(code) or article.description
        ctx[f"product_description2_{code}"] = article.descriptions2.get(code) or article.description2
        # Eenheden staan als code in het ERP; namen per taal volgen later.
        ctx[f"stock_unit_name_{code}"] = article.stock_unit
        ctx[f"package_unit_name_{code}"] = article.packaging.unit if article.packaging else ""
    pack = article.packaging
    ctx["package_qty"] = _number(pack.quantity, lang) if pack else ""
    ctx["package_weight"] = _number(pack.gross_weight, lang) if pack else ""
    specs = []
    for s in article.specifications:
        item = {"label": s.names.get(lang) or s.name, "value": s.values.get(lang) or s.value}
        for code in LANGUAGES:
            item[f"label_{code}"] = s.names.get(code) or s.name
            item[f"value_{code}"] = s.values.get(code) or s.value
        item["value_all"] = " / ".join(dict.fromkeys(item[f"value_{c}"] for c in LANGUAGES if item[f"value_{c}"]))
        specs.append(item)
    ctx["article"] = {"specs": specs}
    return ctx


def supplier_context(analysis: dict | None, overrides: dict, lang: str) -> dict:
    """Waarden uit de analyse van de leveranciers-DoC (aanpassingen van gebruikers winnen).

    Een veld dat niet gevonden werd, blijft weg: dan toont het document [veldnaam].
    """
    ctx: dict = {}
    if analysis:
        for f in analysis.get("fields", []):
            value = f.get(f"value_{lang}") or ""
            if value and f.get("confidence") != "niet_gevonden":
                ctx[f["key"]] = value
        refs = [
            {"reference": r["reference"], "description": r.get(f"description_{lang}") or r.get("description_en", "")}
            for r in analysis.get("legal_references", [])
        ]
        if refs:
            ctx["legal_references"] = refs
    for key, by_lang in (overrides or {}).items():
        if by_lang.get(lang):
            ctx[key] = by_lang[lang]
    return ctx


class BlockImage:
    """Een uitsnede uit de leveranciers-DoC; wordt bij het invullen een afbeelding in Word."""

    def __init__(self, png: bytes, width_mm: float) -> None:
        self.png, self.width_mm = png, width_mm


def block_context(blocks, lang: str) -> dict:
    """Aangeduide blokken -> invulplekken blok_<naam>. Meerdere blokken met dezelfde naam komen onder elkaar."""
    from .blocks import png_size, slot_key

    ctx: dict = {}
    for b in blocks:
        key = slot_key(b.slot)
        if b.mode == "image" and b.image:
            width_px, _ = png_size(b.image)
            value = BlockImage(b.image, min(170.0, width_px / 200 * 25.4))  # uitsnede op 200 dpi
        else:
            value = getattr(b, f"text_{lang}") or b.original
            if not value:
                continue
        ctx.setdefault(key, []).append(value)
    return ctx


def _prepare(tpl: DocxTemplate, context: dict) -> dict:
    """Blokken omzetten naar iets wat docxtpl kan tonen.

    In een eigen alinea ({{p blok_x }}, zo zet de sjabloonmaker het) wordt het een stuk document met
    tekst en afbeeldingen. Midden in een zin ({{ blok_x }}, met de hand in Word) wordt het tekst met
    regeleinden, of de afbeelding.
    """
    from docx.shared import Mm
    from docxtpl import InlineImage, Listing

    xml = tpl.get_xml()
    out = dict(context)
    for key, values in context.items():
        if not (key.startswith("blok_") and isinstance(values, list)):
            continue
        if re.search(r"\{\{p\s+" + key + r"\s*\}\}", xml):
            sub = tpl.new_subdoc()
            for v in values:
                if isinstance(v, BlockImage):
                    sub.add_paragraph().add_run().add_picture(io.BytesIO(v.png), width=Mm(v.width_mm))
                else:
                    for line in v.split("\n"):
                        sub.add_paragraph(line)
            out[key] = sub
            continue
        images = [v for v in values if isinstance(v, BlockImage)]
        texts = [v for v in values if not isinstance(v, BlockImage)]
        if texts or not images:
            out[key] = Listing("\n\n".join(texts))
        else:
            out[key] = InlineImage(tpl, io.BytesIO(images[0].png), width=Mm(images[0].width_mm))
    return out


def render(content: bytes, context: dict) -> bytes:
    tpl = _load(content)
    context = _prepare(tpl, context)
    env = Environment(undefined=_Marker, autoescape=True)
    try:
        tpl.render(context, jinja_env=env, autoescape=True)
    except TemplateError as exc:
        raise TemplateInvalid(f"Fout in een invulplek van het sjabloon: {exc.message}") from exc
    out = io.BytesIO()
    tpl.save(out)
    return out.getvalue()
