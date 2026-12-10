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
