import pytest

from app.routes import planning


@pytest.fixture(autouse=True)
def _clear_cache():
    planning._cache.clear()
    yield
    planning._cache.clear()


def test_only_for_production_planning(client, user_headers):
    for path in ("/api/planning/orders", "/api/planning/trucks", "/api/planning/paper", "/api/planning/machines"):
        assert client.get(path, headers=user_headers).status_code == 403
    assert client.put("/api/planning/orders/32915", json={"urgent": True}, headers=user_headers).status_code == 403


def test_orders_merge_erp_with_entries_and_history(client, admin_headers):
    h = admin_headers
    data = client.get("/api/planning/orders", headers=h).json()
    nums = [o["order_num"] for o in data["orders"]]
    assert "32915" in nums and data["tiles"]["urgent"] == 0
    first = next(o for o in data["orders"] if o["order_num"] == "32908")
    assert first["customer_name"] == "LL" and first["to_make"] == 200000 and first["components"]

    r = client.put("/api/planning/orders/32908", json={"urgent": True, "at_girls": 50000, "remark": " 17/12 - 60.000 "},
                   headers=h)
    assert r.status_code == 200 and r.json()["remark"] == "17/12 - 60.000"
    data = client.get("/api/planning/orders", headers=h).json()
    o = data["orders"][0]
    assert o["order_num"] == "32908" and o["entry"]["urgent"] and o["to_make"] == 150000
    assert data["tiles"]["urgent"] == 1 and data["tiles"]["at_girls"] == 50000

    hist = client.get("/api/planning/history?order_num=32908", headers=h).json()
    assert {c["field"] for c in hist} == {"urgent", "at_girls", "remark"} and hist[0]["user"] == "Admin"
    # zelfde waarde opnieuw: geen nieuwe regel in de geschiedenis
    client.put("/api/planning/orders/32908", json={"urgent": True}, headers=h)
    assert len(client.get("/api/planning/history?order_num=32908", headers=h).json()) == 3


def test_truck_packing_list(client, admin_headers):
    h = admin_headers
    t = client.post("/api/planning/trucks", json={"number": "72", "plate": "QADX-923", "departure": "2026-12-05"},
                    headers=h).json()
    lines = [{"order_num": "32908", "item_num": "DEMO-1002", "description": "sac", "pallets": 2,
              "boxes_per_pallet": 40, "pieces_per_box": 1000, "weight_per_box": 6.7, "pallet_ids": "1+2"},
             {"order_num": ""}]
    r = client.put(f"/api/planning/trucks/{t['id']}/lines", json=lines, headers=h)
    assert r.status_code == 200
    d = r.json()
    assert len(d["lines"]) == 1 and d["totals"] == {"pallets": 2, "boxes": 80, "pieces": 80000, "weight": 536.0}

    o = next(x for x in client.get("/api/planning/orders", headers=h).json()["orders"] if x["order_num"] == "32908")
    assert o["travelling"] == 80000 and o["to_make"] == 120000 and o["trucks"][0]["number"] == "72"
    client.patch(f"/api/planning/trucks/{t['id']}", json={"status": "aangekomen"}, headers=h)
    o = next(x for x in client.get("/api/planning/orders", headers=h).json()["orders"] if x["order_num"] == "32908")
    assert o["travelling"] == 0
    assert client.patch(f"/api/planning/trucks/{t['id']}", json={"status": "weg"}, headers=h).status_code == 400

    x = client.get(f"/api/planning/trucks/{t['id']}/xlsx", headers=h)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert client.delete(f"/api/planning/trucks/{t['id']}", headers=h).status_code == 204
    assert client.get("/api/planning/trucks", headers=h).json()["trucks"] == []


def test_paper_need_stock_route_and_orders(client, admin_headers):
    h = admin_headers
    rows = {r["item_num"]: r for r in client.get("/api/planning/paper", headers=h).json()["rows"]}
    need = rows["GR01962"]["need"]
    assert need > 0 and rows["GR01962"]["ordered"] == 10000
    client.put("/api/planning/paper/gr01962", json={"stock_kg": 100, "rolls": 2}, headers=h)
    s = client.post("/api/planning/paper/shipments", json={"item_num": "GR01962", "kg": 50, "carrier": "Wesly"},
                    headers=h).json()
    r = {r["item_num"]: r for r in client.get("/api/planning/paper", headers=h).json()["rows"]}["GR01962"]
    assert r["stock_kg"] == 100 and r["en_route"] == 50
    assert r["to_send"] == round(max(0, need - 150), 1) and r["short"] == round(max(0, need - 10150), 1)
    client.patch(f"/api/planning/paper/shipments/{s['id']}", json={"arrived": True}, headers=h)
    r = {r["item_num"]: r for r in client.get("/api/planning/paper", headers=h).json()["rows"]}["GR01962"]
    assert r["en_route"] == 0


def test_machines_queue_and_runs(client, admin_headers):
    h = admin_headers
    assert client.post("/api/planning/machines", json={"code": "m5", "name": "Machine 5"}, headers=h).status_code == 201
    assert client.post("/api/planning/machines", json={"code": "M5"}, headers=h).status_code == 409
    client.put("/api/planning/articles/demo-1001", json={"machine": "M5", "glue1": "D2685"}, headers=h)
    run = client.post("/api/planning/runs", json={"machine": "M5", "item_num": "DEMO-1001", "day": "2026-12-01",
                                                  "quantity": 60000, "hours": 16}, headers=h).json()
    assert run["per_shift"] == 30000
    client.put("/api/planning/orders/32237", json={"sequence": 1}, headers=h)
    m = client.get("/api/planning/machines", headers=h).json()["machines"][0]
    assert m["code"] == "M5"
    assert [x["order_num"] for x in m["queue"]][0] == "32237"
    q = m["queue"][0]
    assert q["pieces_per_shift"] == 30000 and q["shifts_needed"] == round(q["to_make"] / 30000, 1)
    arts = client.get("/api/planning/articles", headers=h).json()
    assert arts[0]["item_num"] == "DEMO-1001" and arts[0]["avg_per_shift"] == 30000
    assert client.delete(f"/api/planning/runs/{run['id']}", headers=h).status_code == 204

