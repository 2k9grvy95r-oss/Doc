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


def _upload(client, headers, lang="nl", content=None, name="sjabloon.docx"):
    content = content or make_template("{{ product_reference }} {{ product_description_nl }}")
    return client.post("/api/templates", data={"language": lang}, files={"file": (name, content)}, headers=headers)


def test_upload_and_generate(client, user_headers):
    assert client.get("/api/articles/DEMO-1001/productfiche?lang=nl", headers=user_headers).status_code == 404
    r = _upload(client, user_headers)
    assert r.status_code == 201, r.text
    assert r.json()["unknown"] == []
    listed = client.get("/api/templates", headers=user_headers).json()
    assert [t["language"] for t in listed] == ["nl"]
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
