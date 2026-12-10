"""Blokken aanduiden in de leveranciers-DoC en ze in het sjabloon zetten."""

import io

import docx
import pymupdf

from app.ai import BlockTranslation
from app.blocks import slot_key
from app.main import app
from app.routes.common import get_ai_factory
from app.template_design import Block, Design, build_docx
from test_templates import make_template, text_of


def make_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 100), "1. PRODUCT IDENTIFICATION: aluminium tray")
    page.insert_text((50, 400), "3. LEGAL CONFORMITY: Regulation 1935/2004/EC")
    return doc.tobytes()


class TranslateAi:
    def __init__(self):
        self.calls = []

    def translate_block(self, text, image=None):
        self.calls.append((text, image is not None))
        return BlockTranslation(text_nl="3. WETTELIJKE CONFORMITEIT: Verordening 1935/2004/EG",
                                text_fr="3. CONFORMITÉ LÉGALE", text_en="3. LEGAL CONFORMITY", doubt="")

    def analyze_supplier_doc(self, *a):
        raise RuntimeError("niet nodig")


def _doc(client, headers):
    d = client.post("/api/dossiers", json={"supplier_name": "Contital", "name": "Alu"}, headers=headers).json()
    client.post(f"/api/dossiers/{d['id']}/items", json={"item_num": "DEMO-1001"}, headers=headers)
    r = client.post(f"/api/dossiers/{d['id']}/documents", headers=headers, files=[
        ("files", ("contital.pdf", make_pdf(), "application/pdf")),
        ("files", ("info.docx", make_template("x", with_specs=False),
                   "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
    ])
    return r.json()


def test_slot_key():
    assert slot_key("Wettelijke référenties!") == "blok_wettelijke_referenties"


def test_mark_translate_and_generate(client, user_headers):
    ai = TranslateAi()
    app.dependency_overrides[get_ai_factory] = lambda: (lambda: ai)
    doc = _doc(client, user_headers)
    pdf, word = doc["files"]
    assert client.get(f"/api/documents/{doc['id']}/files/{pdf['id']}/pages", headers=user_headers).json() == {"pages": 1}
    assert client.get(f"/api/documents/{doc['id']}/files/{word['id']}/pages", headers=user_headers).json() == {"pages": 0}
    png = client.get(f"/api/documents/{doc['id']}/files/{pdf['id']}/pages/0", headers=user_headers)
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"

    # Kader rond "3. LEGAL CONFORMITY" (y = 400 van 842).
    r = client.post(f"/api/documents/{doc['id']}/blocks", headers=user_headers, json={
        "file_id": pdf["id"], "page": 0, "x": 0.05, "y": 0.45, "w": 0.9, "h": 0.04, "slot": "Wettelijke referenties"})
    assert r.status_code == 201, r.text
    block = r.json()["blocks"][0]
    assert "LEGAL CONFORMITY" in block["original"] and "PRODUCT" not in block["original"]
    assert block["key"] == "blok_wettelijke_referenties" and block["has_image"]

    # Word-bestanden hebben geen pagina's om aan te duiden.
    bad = client.post(f"/api/documents/{doc['id']}/blocks", headers=user_headers, json={
        "file_id": word["id"], "x": 0, "y": 0, "w": 0.5, "h": 0.5, "slot": "x"})
    assert bad.status_code == 400

    r = client.post(f"/api/blocks/{block['id']}/translate", headers=user_headers)
    assert r.json()["blocks"][0]["text_nl"].startswith("3. WETTELIJKE")
    assert ai.calls[0][0] == block["original"]

    # Tweede blok als afbeelding (tabel ongewijzigd).
    r = client.post(f"/api/documents/{doc['id']}/blocks", headers=user_headers, json={
        "file_id": pdf["id"], "x": 0.05, "y": 0.08, "w": 0.9, "h": 0.06, "slot": "Productfoto", "mode": "image"})
    assert r.json()["blocks"][1]["mode"] == "image"
    assert client.get("/api/block-slots", headers=user_headers).json() == ["Productfoto", "Wettelijke referenties"]

    # Sjabloon uit de sjabloonmaker met beide leveranciersblokken.
    design = Design(blocks=[Block(id="a", type="text", text={"nl": "Begin"}),
                            Block(id="b", type="supplier", slot="Wettelijke referenties"),
                            Block(id="c", type="supplier", slot="Productfoto")])
    t_set = client.post("/api/templates", json={"name": "Blokken"}, headers=user_headers).json()
    up = client.post(f"/api/templates/{t_set['id']}/files", data={"language": "nl"}, headers=user_headers,
                     files={"file": ("s.docx", build_docx(design, "nl"))})
    assert up.status_code in (200, 201), up.text
    out = client.get(f"/api/articles/DEMO-1001/productfiche?lang=nl&doc_id={doc['id']}&template_id={t_set['id']}",
                     headers=user_headers)
    assert out.status_code == 200, out.text
    text = text_of(out.content)
    assert "3. WETTELIJKE CONFORMITEIT" in text and "{{" not in text
    assert len(docx.Document(io.BytesIO(out.content)).inline_shapes) == 1

    # Met de hand in Word: {{ blok_... }} midden in een zin.
    hand = make_template("Wet: {{ blok_wettelijke_referenties }}", "Ontbreekt: {{ blok_bestaat_niet }}", with_specs=False)
    t2 = client.post("/api/templates", json={"name": "Hand"}, headers=user_headers).json()
    client.post(f"/api/templates/{t2['id']}/files", data={"language": "fr"}, headers=user_headers,
                files={"file": ("s.docx", hand)})
    out = client.get(f"/api/articles/DEMO-1001/productfiche?lang=fr&doc_id={doc['id']}&template_id={t2['id']}",
                     headers=user_headers)
    text = text_of(out.content)
    assert "Wet: 3. CONFORMITÉ LÉGALE" in text and "[blok_bestaat_niet]" in text

    # Aanpassen en verwijderen.
    r = client.patch(f"/api/blocks/{block['id']}", json={"text_nl": "Eigen tekst"}, headers=user_headers)
    assert r.json()["blocks"][0]["text_nl"] == "Eigen tekst"
    r = client.delete(f"/api/blocks/{block['id']}", headers=user_headers)
    assert [b["slot"] for b in r.json()["blocks"]] == ["Productfoto"]


def test_manual_translation(client, user_headers):
    app.dependency_overrides.pop(get_ai_factory, None)
    doc = _doc(client, user_headers)
    pdf = doc["files"][0]
    r = client.post(f"/api/documents/{doc['id']}/blocks", headers=user_headers, json={
        "file_id": pdf["id"], "x": 0.05, "y": 0.45, "w": 0.9, "h": 0.04, "slot": "Wet"})
    block = r.json()["blocks"][0]
    assert client.post(f"/api/blocks/{block['id']}/translate", headers=user_headers).status_code == 409
    prompt = client.get(f"/api/blocks/{block['id']}/manual-prompt", headers=user_headers).json()["prompt"]
    assert "LEGAL CONFORMITY" in prompt and "text_fr" in prompt
    answer = TranslateAi().translate_block("x").model_dump_json()
    r = client.post(f"/api/blocks/{block['id']}/manual-result", json={"text": answer}, headers=user_headers)
    assert r.json()["blocks"][0]["text_fr"] == "3. CONFORMITÉ LÉGALE"


def test_question_location_and_copy_previous(client, user_headers):
    from app.ai import DoubtQuestion, SupplierAnalysis

    class Ai(TranslateAi):
        def analyze_supplier_doc(self, files, requirements, answers, articles):
            return SupplierAnalysis(
                supplier_name="Contital", document_title="DoC", document_date="", products="", fields=[],
                legal_references=[], checks=[],
                questions=[DoubtQuestion(topic="wet", question="Welke wet?", options=[], file="contital.pdf", page=1,
                                         quote="LEGAL CONFORMITY: Regulation 1935/2004/EC"),
                           DoubtQuestion(topic="x", question="Iets anders?", options=[], file="", page=0, quote="")])

    app.dependency_overrides[get_ai_factory] = lambda: (lambda: Ai())
    doc = _doc(client, user_headers)
    doc = client.get(f"/api/documents/{doc['id']}", headers=user_headers).json()
    q1, q2 = doc["questions"]
    assert q1["has_location"] and not q2["has_location"]
    loc = client.get(f"/api/questions/{q1['id']}/location", headers=user_headers).json()
    assert loc["file_id"] == doc["files"][0]["id"] and loc["page"] == 0 and len(loc["boxes"]) == 1
    assert 0.4 < loc["boxes"][0]["y"] < 0.5
    assert client.get(f"/api/questions/{q2['id']}/location", headers=user_headers).json()["file_id"] is None

    pdf = doc["files"][0]
    client.post(f"/api/documents/{doc['id']}/blocks", headers=user_headers, json={
        "file_id": pdf["id"], "x": 0.05, "y": 0.45, "w": 0.9, "h": 0.04, "slot": "Wet"})
    # Nieuwe versie met hetzelfde bestand: de blokken overnemen.
    d_id = doc["dossier_id"]
    v2 = client.post(f"/api/dossiers/{d_id}/documents", headers=user_headers,
                     files=[("files", ("contital.pdf", make_pdf(), "application/pdf"))]).json()
    v2 = client.get(f"/api/documents/{v2['id']}", headers=user_headers).json()
    assert v2["previous_blocks"] == 1 and v2["blocks"] == []
    r = client.post(f"/api/documents/{v2['id']}/blocks/copy-previous", headers=user_headers).json()
    assert [b["slot"] for b in r["blocks"]] == ["Wet"]
    assert "LEGAL CONFORMITY" in r["blocks"][0]["original"] and "Overgenomen van versie 1" in r["blocks"][0]["doubt"]
