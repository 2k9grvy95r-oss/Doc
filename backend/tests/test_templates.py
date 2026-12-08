import io

import docx

from app.docgen import build_context, check_template, render
from app.erp.demo import DemoErp


def make_template(*paragraphs: str, with_specs: bool = True) -> bytes:
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    if with_specs:
        t = d.add_table(rows=3, cols=2)
        t.cell(0, 0).text = "{%tr for item in article.specs %}"
        t.cell(1, 0).text = "{{ item.label_fr }}"
        t.cell(1, 1).text = "{{ item.value_fr }}"
        t.cell(2, 0).text = "{%tr endfor %}"
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def text_of(content: bytes) -> str:
    d = docx.Document(io.BytesIO(content))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        parts += [c.text for r in t.rows for c in r.cells]
    return "\n".join(parts)


def test_check_reports_unknown_fields():
    check = check_template(make_template("{{ product_reference }} {{ prodcut_typo }} {{ pfas }}"))
    assert "product_reference" in check["fields"]
    assert check["unknown"] == ["prodcut_typo"]


def test_render_fills_erp_and_marks_supplier_fields():
    article = DemoErp().get_article("DEMO-1001")
    ctx = build_context(article, "fr", "Nico")
    out = render(make_template(
        "{{ product_reference }}: {{ product_description_fr }}",
        "{{ package_qty }} / {{ package_unit_name_fr }} - {{ package_weight }}",
        "Matériau: {{ material_type }}",
        "{{ name_generator }} & Co",
    ), ctx)
    text = text_of(out)
    assert "DEMO-1001: Barquette PP 500 ml transparente" in text
    assert "500 / VERP - 6,5" in text
    assert "[material_type]" in text  # komt later uit de leveranciers-DoC
    assert "Nico & Co" in text
    assert "Apte au contact alimentaire" in text


def _new_set(client, headers, name="ACE standaard DoC", **extra):
    r = client.post("/api/templates", json={"name": name, **extra}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _upload(client, headers, lang="nl", content=None, name="sjabloon.docx", set_id=None):
    if set_id is None:
        listed = client.get("/api/templates", headers=headers).json()
        set_id = listed[0]["id"] if listed else _new_set(client, headers)["id"]
    content = content or make_template("{{ product_reference }} {{ product_description_nl }}")
    return client.post(f"/api/templates/{set_id}/files", data={"language": lang}, files={"file": (name, content)},
                       headers=headers)


def test_upload_and_generate(client, user_headers):
    assert client.get("/api/articles/DEMO-1001/productfiche?lang=nl", headers=user_headers).status_code == 404
    r = _upload(client, user_headers)
    assert r.status_code == 201, r.text
    assert r.json()["files"][0]["unknown"] == []
    listed = client.get("/api/templates", headers=user_headers).json()
    assert listed[0]["is_default"] is True
    assert [t["language"] for t in listed[0]["files"]] == ["nl"]
    r = client.get("/api/articles/DEMO-1001/productfiche?lang=nl", headers=user_headers)
    assert r.status_code == 200
    assert "DEMO-1001 PP bakje 500 ml transparant" in text_of(r.content)
    assert "DoC%20DEMO-1001%20NL.docx" in r.headers["content-disposition"]


def test_upload_rejects_non_docx(client, user_headers):
    assert _upload(client, user_headers, content=b"geen word", name="x.docx").status_code == 400
    assert _upload(client, user_headers, name="x.pdf").status_code == 400
    assert _upload(client, user_headers, lang="de").status_code == 400
    broken = make_template("{{ product_reference ")
    assert _upload(client, user_headers, content=broken).status_code == 400


def test_named_templates_and_choice(client, user_headers):
    first = _new_set(client, user_headers)
    other = _new_set(client, user_headers, name="Zonder specificaties")
    assert first["is_default"] and not other["is_default"]
    assert client.post("/api/templates", json={"name": "Zonder specificaties"},
                       headers=user_headers).status_code == 409
    _upload(client, user_headers, set_id=first["id"], content=make_template("Standaard {{ product_reference }}"))
    _upload(client, user_headers, set_id=other["id"], content=make_template("Ander {{ product_reference }}"))
    r = client.get("/api/articles/DEMO-1001/productfiche?lang=nl", headers=user_headers)
    assert "Standaard DEMO-1001" in text_of(r.content)
    r = client.get(f"/api/articles/DEMO-1001/productfiche?lang=nl&template_id={other['id']}", headers=user_headers)
    assert "Ander DEMO-1001" in text_of(r.content)

    # Ander sjabloon als standaard; het oude standaardsjabloon kan dan weg.
    r = client.patch(f"/api/templates/{other['id']}", json={"is_default": True, "name": "Kort"}, headers=user_headers)
    assert r.json()["name"] == "Kort" and r.json()["is_default"]
    assert client.delete(f"/api/templates/{other['id']}", headers=user_headers).status_code == 400
    assert client.delete(f"/api/templates/{first['id']}", headers=user_headers).status_code == 204
    assert [s["name"] for s in client.get("/api/templates", headers=user_headers).json()] == ["Kort"]

    # Het sjabloon wordt per dossier onthouden.
    d = client.post("/api/dossiers", json={"supplier_name": "X", "name": "Bakjes"}, headers=user_headers).json()
    r = client.patch(f"/api/dossiers/{d['id']}", json={"template_set_id": other["id"]}, headers=user_headers)
    assert r.json()["template_set_id"] == other["id"]
    assert client.patch(f"/api/dossiers/{d['id']}", json={"template_set_id": 999},
                        headers=user_headers).status_code == 404


def test_design_publish_and_generate(client, user_headers):
    s = _new_set(client, user_headers)
    design = client.get(f"/api/templates/{s['id']}/design", headers=user_headers).json()
    assert design["blocks"][0]["text"]["nl"] == "PRODUCTSPECIFICATIE"
    assert design["header_image"].startswith("data:image/")

    design["blocks"] = [
        {"id": "t", "type": "text", "text": {"nl": "**Artikel** {{product_reference}}: {{product_description}} {x}",
                                            "fr": "Article {{product_reference}}"},
         "style": {"bold": False, "size": 16, "color": "#C8102E", "align": "center"}},
        {"id": "f", "type": "fields", "rows": [{"label": {"nl": "Aantal"}, "value": {"nl": "{{package_qty}}"}}],
         "label_bold": True, "label_background": "#DBE7F5"},
        {"id": "s", "type": "specs", "header": {"label": {"nl": "Eigenschap"}, "value": {"nl": "Waarde"}}},
        {"id": "p", "type": "pagebreak"},
        {"id": "l", "type": "legal"},
        {"id": "m", "type": "text", "text": {"nl": "Materiaal: {{material_type}}"}},
    ]
    r = client.put(f"/api/templates/{s['id']}/design", json=design, headers=user_headers)
    assert r.status_code == 200, r.text
    bad = {**design, "blocks": [{"id": "x", "type": "text", "text": {"nl": "{{bestaat_niet}}"}}]}
    client.put(f"/api/templates/{s['id']}/design", json=bad, headers=user_headers)
    assert client.post(f"/api/templates/{s['id']}/publish", headers=user_headers).status_code == 400
    client.put(f"/api/templates/{s['id']}/design", json=design, headers=user_headers)

    r = client.get(f"/api/templates/{s['id']}/design/docx?lang=nl", headers=user_headers)
    assert r.status_code == 200 and check_template(r.content)["unknown"] == []
    r = client.post(f"/api/templates/{s['id']}/publish", headers=user_headers)
    assert [f["language"] for f in r.json()["files"]] == ["nl", "fr", "en"]

    r = client.get(f"/api/articles/DEMO-1001/productfiche?lang=nl&template_id={s['id']}", headers=user_headers)
    text = text_of(r.content)
    assert "Artikel DEMO-1001: PP bakje 500 ml transparant {x}" in text
    assert "Aantal\n500" in text
    assert "Voedselgeschiktheid\nWel voedselgeschikt" in text  # rij per specificatie
    assert "Materiaal: [material_type]" in text
    d = docx.Document(io.BytesIO(r.content))
    bold = [run.text for run in d.paragraphs[0].runs if run.bold]
    assert bold == ["Artikel"]
    r = client.get(f"/api/articles/DEMO-1001/productfiche?lang=fr&template_id={s['id']}", headers=user_headers)
    assert "Article DEMO-1001" in text_of(r.content)


def test_field_catalog_and_sample(client, user_headers):
    groups = client.get("/api/templates/fields", headers=user_headers).json()
    assert {g["name"] for g in groups} >= {"Artikel (ERP)", "Leveranciers-DoC"}
    r = client.get("/api/templates/sample?item_num=DEMO-1001&lang=fr", headers=user_headers).json()
    assert r["values"]["product_description"] == "Barquette PP 500 ml transparente"
    assert r["specs"]
