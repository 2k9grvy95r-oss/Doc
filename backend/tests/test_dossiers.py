"""Regelgevingen en leveranciers-DoC's, met een nagebootste AI."""

import io

import docx
import pytest

from app.ai import (
    DoubtQuestion, FieldValue, LegalReference, RequirementCheck, RequirementDraft, RequirementList,
    SupplierAnalysis, _schema, content_blocks, InputFile,
)
from app.main import app
from app.routes.common import get_ai_factory
from test_templates import make_template, text_of


class FakeAi:
    def __init__(self):
        self.calls = []

    def extract_requirements(self, file, name_hint):
        self.calls.append(("extract", file.filename))
        return RequirementList(regulation_name=name_hint, reference="(EU) 10/2011", requirements=[
            RequirementDraft(code="Art. 12", title="Globale migratie", text="OML 10 mg/dm²", citation="...", severity="kritiek"),
            RequirementDraft(code="Art. 15", title="Verklaring", text="Schriftelijke verklaring", citation="...", severity="hoog"),
        ])

    def analyze_supplier_doc(self, files, requirements, answers, articles):
        self.calls.append(("analyze", [f.filename for f in files], requirements, answers, articles))
        return SupplierAnalysis(
            supplier_name="Silver Plastics", document_title="DoC PP", document_date="2026-02-06", products="PP trays",
            fields=[
                FieldValue(key="material_type", value_en="Polypropylene", value_nl="Polypropyleen",
                           value_fr="Polypropylène", source="p.1", confidence="zeker"),
                FieldValue(key="pfas", value_en="", value_nl="", value_fr="", source="", confidence="niet_gevonden"),
            ],
            legal_references=[LegalReference(reference="(EU) 10/2011", description_en="Plastics",
                                             description_nl="Kunststoffen", description_fr="Plastiques", source="p.1")],
            checks=[RequirementCheck(requirement_id=r["id"], status="voldaan", explanation="ok", source="p.1")
                    for r in requirements],
            questions=[] if answers else [DoubtQuestion(topic="pfas", question="Bevat het PFAS?", options=["Nee", "Ja"], file="", page=0, quote="")],
        )


@pytest.fixture
def fake_ai(client):
    ai = FakeAi()
    app.dependency_overrides[get_ai_factory] = lambda: (lambda: ai)
    return ai


def test_schema_is_strict():
    s = _schema(SupplierAnalysis)
    field = s["$defs"]["FieldValue"]
    assert field["additionalProperties"] is False and "key" in field["required"]
    assert "title" in _schema(RequirementList)["$defs"]["RequirementDraft"]["properties"]


def test_word_becomes_text_block():
    d = docx.Document()
    d.add_paragraph("Konformitätserklärung")
    out = io.BytesIO()
    d.save(out)
    f = InputFile(filename="doc.docx", media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                  content=out.getvalue())
    block = content_blocks(f)[1]
    assert block["source"]["type"] == "text" and "Konformit" in block["source"]["data"]


def test_regulation_flow(client, user_headers, fake_ai):
    r = client.post("/api/regulations", data={"name": "Kunststoffen", "transition_end": "2099-01-01"},
                    files={"file": ("1011.pdf", b"%PDF-1.4 test")}, headers=user_headers)
    assert r.status_code == 201, r.text
    reg = client.get(f"/api/regulations/{r.json()['id']}", headers=user_headers).json()
    assert reg["status"] == "klaar" and reg["reference"] == "(EU) 10/2011"
    assert reg["state"] == "In overgang"
    assert [q["severity"] for q in reg["requirements"]] == ["kritiek", "hoog"]
    req_id = reg["requirements"][1]["id"]
    bad = client.patch(f"/api/requirements/{req_id}", json={"severity": "beperkt"}, headers=user_headers)
    assert bad.status_code == 400  # uitleg verplicht
    ok = client.patch(f"/api/requirements/{req_id}", json={"severity": "beperkt", "severity_note": "Enkel info"},
                      headers=user_headers)
    assert ok.json()["severity"] == "beperkt" and ok.json()["ai_severity"] == "hoog"
    # Opnieuw laten lezen behoudt de aangepaste ernst.
    client.post(f"/api/regulations/{reg['id']}/extract", headers=user_headers)
    again = client.get(f"/api/regulations/{reg['id']}", headers=user_headers).json()
    assert again["requirements"][1]["severity"] == "beperkt"


def test_upload_rejects_unknown_type(client, user_headers, fake_ai):
    r = client.post("/api/regulations", data={"name": "x"}, files={"file": ("x.exe", b"MZ")}, headers=user_headers)
    assert r.status_code == 400


def test_dossier_flow_with_questions_and_doc(client, user_headers, fake_ai):
    client.post("/api/regulations", data={"name": "Kunststoffen"}, files={"file": ("1011.pdf", b"%PDF")},
                headers=user_headers)
    d = client.post("/api/dossiers", json={"supplier_name": "Silver Plastics", "name": "PP schalen"},
                    headers=user_headers).json()
    assert client.post(f"/api/dossiers/{d['id']}/items", json={"item_num": "BESTAATNIET"},
                       headers=user_headers).status_code == 404
    d = client.post(f"/api/dossiers/{d['id']}/items", json={"item_num": "DEMO-1001"}, headers=user_headers).json()
    assert [i["item_num"] for i in d["items"]] == ["DEMO-1001"]

    r = client.post(f"/api/dossiers/{d['id']}/documents", headers=user_headers, files=[
        ("files", ("KonfErkl.pdf", b"%PDF-1.4", "application/pdf")),
        ("files", ("bijlage.pdf", b"%PDF-1.4", "application/pdf")),
    ])
    assert r.status_code == 201, r.text
    doc = client.get(f"/api/documents/{r.json()['id']}", headers=user_headers).json()
    assert doc["status"] == "klaar" and doc["version"] == 1
    _, filenames, reqs, answers, articles = fake_ai.calls[-1]
    assert filenames == ["KonfErkl.pdf", "bijlage.pdf"] and len(reqs) == 2 and articles[0]["item_num"] == "DEMO-1001"
    assert sorted(doc["requirements"].values())[0] == "(EU) 10/2011 Art. 12: Globale migratie"
    assert doc["summary"]["open_questions"] == 1 and doc["summary"]["missing_fields"] == ["pfas"]
    assert doc["summary"]["ready"] is False

    q = doc["questions"][0]
    client.post(f"/api/questions/{q['id']}/answer", json={"answer": "Nee"}, headers=user_headers)
    client.post(f"/api/documents/{doc['id']}/analyze", headers=user_headers)
    assert fake_ai.calls[-1][3] == [{"topic": "pfas", "question": "Bevat het PFAS?", "answer": "Nee"}]
    client.patch(f"/api/documents/{doc['id']}/fields", json={"key": "pfas", "lang": "nl", "value": "Geen PFAS toegevoegd"},
                 headers=user_headers)
    doc = client.get(f"/api/documents/{doc['id']}", headers=user_headers).json()
    assert doc["summary"]["ready"] is True

    # DoC maken met de waarden van de leverancier.
    t_set = client.post("/api/templates", json={"name": "Standaard"}, headers=user_headers).json()
    client.post(f"/api/templates/{t_set['id']}/files", data={"language": "nl"}, headers=user_headers,
                files={"file": ("s.docx", make_template(
        "Materiaal: {{ material_type }}", "PFAS: {{ pfas }}", "BPA: {{ bpa_declaration }}", "Versie {{ version }}",
        with_specs=False))})
    out = client.get(f"/api/articles/DEMO-1001/productfiche?lang=nl&doc_id={doc['id']}", headers=user_headers)
    text = text_of(out.content)
    assert "Materiaal: Polypropyleen" in text and "PFAS: Geen PFAS toegevoegd" in text
    assert "[bpa_declaration]" in text and "Versie 1" in text

    # Nieuwe versie wordt de huidige.
    client.post(f"/api/dossiers/{d['id']}/documents", headers=user_headers,
                files=[("files", ("v2.pdf", b"%PDF", "application/pdf"))])
    d = client.get(f"/api/dossiers/{d['id']}", headers=user_headers).json()
    assert [(x["version"], x["current"]) for x in d["documents"]] == [(2, True), (1, False)]
    listed = client.get("/api/dossiers", headers=user_headers).json()
    assert listed[0]["latest"]["version"] == 2

    client.patch(f"/api/dossiers/{d['id']}", json={"archived": True}, headers=user_headers)
    assert client.get("/api/dossiers", headers=user_headers).json() == []


def test_analysis_error_is_shown(client, user_headers):
    class Broken:
        def analyze_supplier_doc(self, *a):
            raise RuntimeError("AI weg")

    app.dependency_overrides[get_ai_factory] = lambda: (lambda: Broken())
    d = client.post("/api/dossiers", json={"supplier_name": "X", "name": "Y"}, headers=user_headers).json()
    r = client.post(f"/api/dossiers/{d['id']}/documents", headers=user_headers,
                    files=[("files", ("a.pdf", b"%PDF", "application/pdf"))])
    doc = client.get(f"/api/documents/{r.json()['id']}", headers=user_headers).json()
    assert doc["status"] == "fout" and "AI weg" in doc["error"]


def test_supplier_items_with_checkboxes(client, user_headers):
    assert client.get("/api/suppliers?q=silver", headers=user_headers).json()[0]["supplier_num"] == "1001"
    a = client.post("/api/dossiers", json={"supplier_name": "Silver Plastics GmbH", "supplier_num": "1001", "name": "PP"},
                    headers=user_headers).json()
    b = client.post("/api/dossiers", json={"supplier_name": "Silver Plastics GmbH", "supplier_num": "1001", "name": "PET"},
                    headers=user_headers).json()
    r = client.put(f"/api/dossiers/{a['id']}/items", json={"item_nums": ["DEMO-1001"]}, headers=user_headers)
    assert [i["item_num"] for i in r.json()["items"]] == ["DEMO-1001"]
    items = client.get(f"/api/dossiers/{b['id']}/supplier-items", headers=user_headers).json()
    assert {i["item_num"]: i["dossiers"] for i in items} == {"DEMO-1001": ["PP"], "DEMO-1002": []}
    bad = client.put(f"/api/dossiers/{b['id']}/items", json={"item_nums": ["DEMO-2001"]}, headers=user_headers)
    assert bad.status_code == 400  # artikel van een andere leverancier
    r = client.put(f"/api/dossiers/{a['id']}/items", json={"item_nums": []}, headers=user_headers)
    assert r.json()["items"] == []


def test_manual_mode_without_api_key(client, user_headers):
    # Zonder sleutel en zonder nagebootste AI: handmatige modus.
    app.dependency_overrides.pop(get_ai_factory, None)
    r = client.post("/api/regulations", data={"name": "Kunststoffen"}, files={"file": ("1011.pdf", b"%PDF")},
                    headers=user_headers)
    reg_id = r.json()["id"]
    assert client.get(f"/api/regulations/{reg_id}", headers=user_headers).json()["status"] == "handmatig"
    prompt = client.get(f"/api/regulations/{reg_id}/manual-prompt", headers=user_headers).json()["prompt"]
    assert "1011.pdf" in prompt and '"requirements"' in prompt
    answer = FakeAi().extract_requirements(InputFile(filename="x", media_type="application/pdf", content=b""), "K")
    bad = client.post(f"/api/regulations/{reg_id}/manual-result", json={"text": "sorry, geen JSON"}, headers=user_headers)
    assert bad.status_code == 400
    ok = client.post(f"/api/regulations/{reg_id}/manual-result",
                     json={"text": "Hier is het:\n```json\n" + answer.model_dump_json() + "\n```"}, headers=user_headers)
    assert ok.status_code == 200 and ok.json()["status"] == "klaar" and len(ok.json()["requirements"]) == 2

    d = client.post("/api/dossiers", json={"supplier_name": "X", "name": "Y"}, headers=user_headers).json()
    doc = client.post(f"/api/dossiers/{d['id']}/documents", headers=user_headers,
                      files=[("files", ("a.pdf", b"%PDF", "application/pdf"))]).json()
    assert client.get(f"/api/documents/{doc['id']}", headers=user_headers).json()["status"] == "handmatig"
    prompt = client.get(f"/api/documents/{doc['id']}/manual-prompt", headers=user_headers).json()["prompt"]
    reqs = client.get(f"/api/regulations/{reg_id}", headers=user_headers).json()["requirements"]
    assert all(f'"id": {r["id"]}' in prompt for r in reqs) and "a.pdf" in prompt
    analysis = FakeAi().analyze_supplier_doc([], [{"id": r["id"]} for r in reqs], [], [])
    ok = client.post(f"/api/documents/{doc['id']}/manual-result", json={"text": analysis.model_dump_json()},
                     headers=user_headers)
    assert ok.status_code == 200 and ok.json()["status"] == "klaar" and len(ok.json()["questions"]) == 1
    wrong = analysis.model_copy(update={"checks": [analysis.checks[0].model_copy(update={"requirement_id": 999})]})
    assert client.post(f"/api/documents/{doc['id']}/manual-result", json={"text": wrong.model_dump_json()},
                       headers=user_headers).status_code == 400
