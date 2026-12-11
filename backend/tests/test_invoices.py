import base64
from datetime import date, timedelta

import pytest

from app.models import User
from app.security import hash_password
from conftest import login

UBL = """<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
 <cbc:ID>{number}</cbc:ID>
 <cbc:IssueDate>2026-12-02</cbc:IssueDate>
 <cbc:DueDate>2027-01-01</cbc:DueDate>
 <cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
 {order}
 <cac:AdditionalDocumentReference><cbc:ID>pdf</cbc:ID>
  <cac:Attachment><cbc:EmbeddedDocumentBinaryObject mimeCode="application/pdf" filename="f.pdf">{pdf}</cbc:EmbeddedDocumentBinaryObject></cac:Attachment>
 </cac:AdditionalDocumentReference>
 <cac:AccountingSupplierParty><cac:Party>
  <cbc:EndpointID schemeID="9925">{vat}</cbc:EndpointID>
  <cac:PartyName><cbc:Name>Leverancier</cbc:Name></cac:PartyName>
  <cac:PartyTaxScheme><cbc:CompanyID>{vat}</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>
 </cac:Party></cac:AccountingSupplierParty>
 <cac:TaxTotal><cbc:TaxAmount currencyID="EUR">100.00</cbc:TaxAmount></cac:TaxTotal>
 <cac:LegalMonetaryTotal>
  <cbc:TaxExclusiveAmount currencyID="EUR">10546.00</cbc:TaxExclusiveAmount>
  <cbc:TaxInclusiveAmount currencyID="EUR">10646.00</cbc:TaxInclusiveAmount>
 </cac:LegalMonetaryTotal>
 <cac:InvoiceLine><cbc:ID>1</cbc:ID><cbc:InvoicedQuantity unitCode="C62">120000</cbc:InvoicedQuantity>
  <cbc:LineExtensionAmount currencyID="EUR">7344.00</cbc:LineExtensionAmount>
  <cac:OrderLineReference><cbc:LineID>1</cbc:LineID></cac:OrderLineReference>
  <cac:Item><cbc:Name>PP tray 500ml</cbc:Name><cac:SellersItemIdentification><cbc:ID>SP-500</cbc:ID></cac:SellersItemIdentification></cac:Item>
  <cac:Price><cbc:PriceAmount currencyID="EUR">61.20</cbc:PriceAmount><cbc:BaseQuantity>1000</cbc:BaseQuantity></cac:Price>
 </cac:InvoiceLine>
 <cac:InvoiceLine><cbc:ID>2</cbc:ID><cbc:InvoicedQuantity unitCode="MTK">8000</cbc:InvoicedQuantity>
  <cbc:LineExtensionAmount currencyID="EUR">3280.00</cbc:LineExtensionAmount>
  <cac:Item><cbc:Name>PET film</cbc:Name><cac:SellersItemIdentification><cbc:ID>SP-F40</cbc:ID></cac:SellersItemIdentification></cac:Item>
  <cac:Price><cbc:PriceAmount currencyID="EUR">0.41</cbc:PriceAmount></cac:Price>
 </cac:InvoiceLine>
</Invoice>"""


def ubl(number="2026-88412", po="4500231", vat="DE123456789"):
    order = f"<cac:OrderReference><cbc:ID>{po}</cbc:ID></cac:OrderReference>" if po else ""
    pdf = base64.b64encode(b"%PDF-1.4 test").decode()
    return UBL.format(number=number, order=order, vat=vat, pdf=pdf).encode()


@pytest.fixture
def setup(client, session_factory, admin_headers, tmp_path, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "archive_dir", str(tmp_path))
    with session_factory() as s:
        s.add(User(email="an@test.be", name="An", password_hash=hash_password("wachtwoord-an-1")))
        s.add(User(email="tom@test.be", name="Tom", password_hash=hash_password("wachtwoord-tom-1")))
        s.commit()
        ids = {u.name: u.id for u in s.query(User)}
    # Admin = inboeker (beheerders hebben alles). An keurt Silver Plastics (1001) goed.
    r = client.put("/api/facturen/instellingen/leveranciers/1001", headers=admin_headers,
                   json={"supplier_name": "Silver Plastics GmbH", "kind": "auto", "approver_id": ids["An"],
                         "booker_id": ids["Admin"]})
    assert r.status_code == 200, r.text
    return {"ids": ids, "an": login(client, "an@test.be", "wachtwoord-an-1"),
            "tom": login(client, "tom@test.be", "wachtwoord-tom-1")}


def upload(client, headers, content, name="f.xml"):
    return client.post("/api/facturen/opladen", headers=headers, files={"file": (name, content)})


def test_peppol_goods_invoice_is_compared_with_po_and_reception(client, admin_headers, setup):
    r = upload(client, admin_headers, ubl())
    assert r.status_code == 200, r.text
    inv = r.json()
    assert inv["supplier_num"] == "1001" and inv["kind"] == "goederen" and inv["status"] == "te_keuren"
    assert inv["has_pdf"] and inv["total_excl"] == 10546.0
    first, second = inv["lines_detail"]
    assert first["match"] == "ok" and first["unit_price"] == pytest.approx(0.0612)
    assert second["match"] == "verschil" and "200 meer gefactureerd dan ontvangen" in second["match_note"]
    # Dezelfde factuur nog eens: geweigerd als dubbel.
    assert upload(client, admin_headers, ubl()).status_code == 409


def test_approver_flow_with_difference_hold_release_and_booking(client, admin_headers, setup):
    inv = upload(client, admin_headers, ubl()).json()
    an, tom = setup["an"], setup["tom"]
    mine = client.get("/api/facturen/mijn", headers=an).json()
    assert mine["tiles"] == {"to_approve": 1, "with_difference": 1, "on_hold": 0}
    assert client.get("/api/facturen/teller", headers=an).json() == {"to_approve": 1}
    assert client.get("/api/facturen/mijn", headers=tom).json()["invoices"] == []
    assert client.get(f"/api/facturen/{inv['id']}", headers=tom).status_code == 403

    line = inv["lines_detail"][1]["id"]
    assert client.put(f"/api/facturen/{inv['id']}/lijnen/{line}", headers=an, json={"project": "Proef X"}).status_code == 200
    assert client.post(f"/api/facturen/{inv['id']}/op-wacht", headers=an, json={"remark": ""}).status_code == 400
    r = client.post(f"/api/facturen/{inv['id']}/op-wacht", headers=an, json={"remark": "Wacht op creditnota"})
    assert r.json()["status"] == "op_wacht"
    # De inboeker kan vrijgeven.
    assert client.post(f"/api/facturen/{inv['id']}/vrijgeven", headers=admin_headers, json={}).json()["status"] == "te_keuren"
    # Met verschil goedkeuren vraagt een opmerking.
    assert client.post(f"/api/facturen/{inv['id']}/goedkeuren", headers=an, json={"remark": ""}).status_code == 400
    r = client.post(f"/api/facturen/{inv['id']}/goedkeuren", headers=an, json={"remark": "Creditnota volgt"})
    assert r.json()["status"] == "goedgekeurd" and r.json()["approved_by"] == "An"
    assert r.json()["lines_detail"][1]["project"] == "Proef X"

    overview = client.get("/api/facturen", headers=admin_headers).json()
    assert [x["id"] for x in overview["to_book"]] == [inv["id"]]
    assert client.post(f"/api/facturen/{inv['id']}/inboeken", headers=an, json={"booking_number": "1"}).status_code == 403
    r = client.post(f"/api/facturen/{inv['id']}/inboeken", headers=admin_headers, json={"booking_number": "2026-04412"})
    assert r.json()["status"] == "ingeboekt" and r.json()["booking_number"] == "2026-04412"
    found = client.get("/api/facturen?q=2026-04412", headers=admin_headers).json()["results"]
    assert [x["id"] for x in found] == [inv["id"]]

    # Na inboeken staat de factuur in het archief, vindbaar op artikel, omschrijving en factuurgegevens.
    doc_id = r.json()["archive_doc_id"]
    assert doc_id
    for q in ("DEMO-1002", "PET film", "2026-04412", "Proef X", "4500231", "2026-88412"):
        hits = client.get("/api/archive/docs", params={"q": q}, headers=admin_headers).json()["items"]
        assert [h["id"] for h in hits] == [doc_id], q
    doc = client.get("/api/archive/docs", params={"kind": "artikel", "key": "DEMO-1001"}, headers=admin_headers).json()
    assert doc["items"][0]["doc_type"] == "factuur" and doc["items"][0]["department"] == "boekhouding"


def test_substitute_sees_and_approves_during_leave(client, admin_headers, setup):
    inv = upload(client, admin_headers, ubl(po="")).json()
    assert inv["kind"] == "diensten" and all(x["match"] == "" for x in inv["lines_detail"])
    ids, an, tom = setup["ids"], setup["an"], setup["tom"]
    # An kan geen vervanging voor iemand anders instellen, wel voor zichzelf.
    body = {"approver_id": ids["Admin"], "substitute_id": ids["Tom"], "date_from": str(date.today()),
            "date_to": str(date.today() + timedelta(days=5))}
    assert client.post("/api/facturen/instellingen/vervanging", headers=an, json=body).status_code == 403
    body["approver_id"] = ids["An"]
    assert client.post("/api/facturen/instellingen/vervanging", headers=an, json=body).status_code == 200
    mine = client.get("/api/facturen/mijn", headers=tom).json()
    assert mine["replacing"] == ["An"] and mine["invoices"][0]["on_behalf_of"] == "An"
    r = client.post(f"/api/facturen/{inv['id']}/goedkeuren", headers=tom, json={"remark": ""})
    assert r.status_code == 200 and r.json()["approved_by"] == "Tom"


def test_kind_override_per_supplier(client, admin_headers, setup):
    client.put("/api/facturen/instellingen/leveranciers/1001", headers=admin_headers,
               json={"supplier_name": "Silver", "kind": "diensten", "approver_id": setup["ids"]["An"]})
    inv = upload(client, admin_headers, ubl()).json()
    assert inv["kind"] == "diensten"


def test_unknown_supplier_and_pdf_are_completed_by_booker(client, admin_headers, setup):
    inv = upload(client, admin_headers, ubl(vat="NL999999999B01")).json()
    assert inv["status"] == "niet_herkend"
    pdf = upload(client, admin_headers, b"%PDF-1.4 scan", name="scan.pdf").json()
    assert pdf["status"] == "niet_herkend" and pdf["source"] == "pdf"
    r = client.put(f"/api/facturen/{pdf['id']}", headers=admin_headers,
                   json={"supplier_num": "1001", "supplier_name": "Silver", "invoice_number": "77", "po_num": "4500231"})
    assert r.json()["status"] == "te_keuren" and r.json()["kind"] == "goederen"
    r = client.put(f"/api/facturen/{pdf['id']}/lijnen", headers=admin_headers,
                   json=[{"description": "Bakjes", "item_num": "DEMO-1001", "quantity": 120000, "unit_price": 0.0612}])
    assert r.json()["lines_detail"][0]["match"] == "ok"
    overview = client.get("/api/facturen", headers=admin_headers).json()
    assert overview["tiles"]["unrecognised"] == 1 and overview["tiles"]["waiting"] == 1
    assert client.get(f"/api/facturen/{pdf['id']}/pdf", headers=admin_headers).content == b"%PDF-1.4 scan"


def test_settings_need_bookkeeping(client, user_headers, setup):
    assert client.get("/api/facturen/instellingen/leveranciers", headers=user_headers).status_code == 403
    assert client.get("/api/facturen", headers=user_headers).status_code == 403


def test_mailbox_message_with_peppol_and_pdf(session_factory, tmp_path, monkeypatch):
    from app import mailbox
    from app.config import get_settings
    from app.erp.demo import DemoErp
    from app.models import PurchaseInvoice

    monkeypatch.setattr(get_settings(), "archive_dir", str(tmp_path))
    with session_factory() as db:
        text = mailbox.process_message(db, DemoErp(), [("inv.xml", "application/xml", ubl(number="A1"))],
                                       mail_id="m1", mail_from="x@y.be", subject="Factuur", received_at=None)
        assert text.startswith("1 factuur")
        text = mailbox.process_message(db, DemoErp(), [("scan.pdf", "application/pdf", b"%PDF-1.4")],
                                       mail_id="m2", mail_from="x@y.be", subject="Factuur pdf", received_at=None)
        assert db.query(PurchaseInvoice).count() == 2
        assert mailbox.process_message(db, DemoErp(), [("logo.png", "image/png", b"x")], mail_id="m3", mail_from="",
                                       subject="", received_at=None) == "geen factuur in de bijlagen"


def extraction(**over):
    data = {
        "is_invoice": True, "doc_type": "factuur", "supplier_name": "Silver Plastics", "supplier_vat": "DE 123456789",
        "invoice_number": "PDF-1", "invoice_date": "2026-12-03", "due_date": "", "currency": "EUR",
        "po_num": "4500231", "payment_ref": "", "total_excl": 7344.0, "total_vat": None, "total_incl": None,
        "lines": [{"description": "PP tray", "supplier_item": "SP-500", "buyer_item": "", "quantity": 120000,
                   "unit": "ST", "unit_price": 0.0612, "amount": 7344.0, "po_line": None}],
        "doubts": [],
    }
    data.update(over)
    return data


def test_pdf_invoice_read_via_claude_desktop(client, admin_headers, setup):
    import json

    inv = upload(client, admin_headers, b"%PDF-1.4 scan", name="scan.pdf").json()
    assert inv["ai_status"] == "handmatig"  # geen API-sleutel in de tests
    prompt = client.get(f"/api/facturen/{inv['id']}/ai-opdracht", headers=admin_headers).json()["prompt"]
    assert "scan.pdf" in prompt and "supplier_vat" in prompt
    bad = client.post(f"/api/facturen/{inv['id']}/ai-antwoord", headers=admin_headers, json={"text": "geen json"})
    assert bad.status_code == 400
    answer = "```json\n" + json.dumps(extraction(total_excl=7000.0)) + "\n```"
    r = client.post(f"/api/facturen/{inv['id']}/ai-antwoord", headers=admin_headers, json={"text": answer})
    d = r.json()
    assert r.status_code == 200 and d["ai_status"] == "klaar" and d["status"] == "niet_herkend"
    assert d["supplier_num"] == "1001" and d["kind"] == "goederen" and d["lines_detail"][0]["match"] == "ok"
    assert "verschilt van het totaal" in d["ai_note"]
    r = client.post(f"/api/facturen/{inv['id']}/bevestigen", headers=admin_headers)
    assert r.json()["status"] == "te_keuren"


def test_pdf_invoice_read_with_api(client, admin_headers, setup):
    from app.ai import InvoiceExtraction
    from app.main import app
    from app.routes.common import get_ai_factory

    class FakeAi:
        def read_invoice(self, file):
            assert file.content == b"%PDF-1.4 scan"
            return InvoiceExtraction.model_validate(extraction(supplier_vat="NL1"))

    app.dependency_overrides[get_ai_factory] = lambda: FakeAi
    inv = upload(client, admin_headers, b"%PDF-1.4 scan", name="scan.pdf").json()
    d = client.get(f"/api/facturen/{inv['id']}", headers=admin_headers).json()
    assert d["ai_status"] == "klaar" and d["invoice_number"] == "PDF-1"
    assert "niet gevonden in Adequat" in d["ai_note"]
    assert client.post(f"/api/facturen/{inv['id']}/bevestigen", headers=admin_headers).status_code == 400


def test_purchase_order_and_receptions_shown(client, admin_headers, setup):
    inv = upload(client, admin_headers, ubl()).json()
    po = client.get(f"/api/facturen/{inv['id']}/bestelbon", headers=setup["an"]).json()
    assert po["po_num"] == "4500231" and po["receptions"][0]["delivery_note"] == "LS-9001"
    assert client.get(f"/api/facturen/{inv['id']}/bestelbon", headers=setup["tom"]).status_code == 403
    other = upload(client, admin_headers, ubl(number="X2", po="")).json()
    assert client.get(f"/api/facturen/{other['id']}/bestelbon", headers=admin_headers).status_code == 404
