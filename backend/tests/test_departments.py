def test_production_dashboard_only_for_members(client, user_headers, admin_headers):
    assert client.get("/api/departments/productieplanning", headers=user_headers).status_code == 403
    r = client.get("/api/departments/productieplanning", headers=admin_headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["tiles"] == {"late": 1, "today": 2, "this_week": data["tiles"]["this_week"], "finished_today": 0}
    late = [o for o in data["orders"] if o["late"]]
    assert [o["order_num"] for o in late] == ["7000"] and late[0]["description"] == "PP bakje 500 ml transparant"
    assert all(o["plan_date"] >= data["today"] for o in data["orders"] if not o["late"])
    assert {m["machine"] for m in data["machines"]} == {"THERMO1", "THERMO2", "SNIJ1"}


def test_purchasing_dashboard_open_orders_and_expected(client, user_headers, admin_headers):
    from datetime import date, timedelta

    assert client.get("/api/departments/aankoop", headers=user_headers).status_code == 403
    r = client.get("/api/departments/aankoop", headers=admin_headers)
    assert r.status_code == 200, r.text
    data = r.json()
    t = data["tiles"]
    assert t["orders"] == 7 and t["lines"] == 8 and t["late"] == 1 and t["no_date"] == 1
    assert t["unconfirmed"] == 3
    late = [x for x in data["lines"] if x["late"]]
    assert [x["po_num"] for x in late] == ["90071"] and late[0]["expected"] < data["today"]
    # gesorteerd op verwachte datum, zonder datum achteraan; open aantal = besteld - geleverd
    assert data["lines"][-1]["po_num"] == "90084" and data["lines"][-1]["expected"] is None
    folie = next(x for x in data["lines"] if x["item_num"] == "DEMO-1002")
    assert folie["open_qty"] == 6000
    # bevestigde datum gaat voor op de gevraagde
    bon = next(x for x in data["lines"] if x["po_num"] == "4500244")
    assert bon["confirmed_date"] is None and bon["expected"] == (date.today() + timedelta(days=12)).isoformat()


def test_purchasing_report_two_periods_with_margin(client, admin_headers, user_headers):
    q = "supplier=1001&a_from=2025-01-01&a_to=2025-12-31&b_from=2026-01-01&b_to=2026-12-31"
    assert client.get(f"/api/departments/aankoop/rapport?{q}", headers=user_headers).status_code == 403
    r = client.get(f"/api/departments/aankoop/rapport?{q}", headers=admin_headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["types"] == ["B-KL", "P-ST"]
    by = {x["item_num"]: x for x in data["items"]}
    bak = by["DEMO-1001"]
    assert bak["type"] == "P-ST" and bak["qty_a"] == 60000 and bak["qty_b"] == 72000 and bak["change"] == 20.0
    assert bak["price_a"] == 0.061 and bak["margin_a"] == round((0.075 - 0.061) / 0.075 * 100, 1)
    assert bak["margin_b"] < bak["margin_a"] and bak["margin_diff"] == round(bak["margin_b"] - bak["margin_a"], 1)
    assert by["DEMO-1003"]["stop"] is True
    bad = client.get("/api/departments/aankoop/rapport?supplier=1001&a_from=2026-02-01&a_to=2026-01-01"
                     "&b_from=2026-01-01&b_to=2026-12-31", headers=admin_headers)
    assert bad.status_code == 400
