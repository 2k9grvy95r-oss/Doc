from datetime import date, datetime, timedelta

import pytest

from app import deliveries as slots
from app.routes import deliveries as routes


@pytest.fixture(autouse=True)
def _clear_failures():
    routes._failures.clear()
    yield
    routes._failures.clear()


def _next_weekday(start: date, weekday: int = 2) -> date:
    d = start + timedelta(days=3)
    while d.isoweekday() != weekday:
        d += timedelta(days=1)
    return d


def _setup(client, h):
    client.put("/api/leveringen/instellingen", headers=h, json={
        "day_start": "07:00", "day_end": "11:00", "slot_minutes": 60, "breaks": "09:00-10:00", "weekdays": "1,2,3,4,5",
        "days_ahead": 28, "min_notice_hours": 12, "closed_days": ""})
    g1 = client.post("/api/leveringen/poorten", headers=h, json={"name": "Poort 1", "max_pallets": 26}).json()
    g3 = client.post("/api/leveringen/poorten", headers=h,
                     json={"name": "Poort 3", "kind": "container", "max_pallets": 20, "max_containers": 2,
                           "position": 3}).json()
    return g1, g3


def _supplier(client, h, email="jan@silver.de", num="1001"):
    r = client.post("/api/leveringen/logins", headers=h, json={"supplier_num": num, "email": email, "name": "Jan"})
    assert r.status_code == 201, r.text
    pw = r.json()["password"]
    assert r.json()["supplier_name"] == "Silver Plastics GmbH" if num == "1001" else True
    tok = client.post("/api/leverancier/login", data={"username": email.upper(), "password": pw}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}, pw


def test_slot_times_skip_breaks():
    cfg = slots.DockConfig(day_start="07:00", day_end="12:00", slot_minutes=60, breaks="09:30-10:00")
    assert slots.slot_times(cfg) == ["07:00", "08:00", "10:00", "11:00"]


def test_logins_only_for_admin_and_tokens_are_separate(client, admin_headers, user_headers):
    assert client.get("/api/leveringen/logins", headers=user_headers).status_code == 403
    assert client.get("/api/leveringen/dag?day=2026-12-15", headers=user_headers).status_code == 403
    s, _ = _supplier(client, admin_headers)
    me = client.get("/api/leverancier/me", headers=s).json()
    assert me["supplier_num"] == "1001" and me["must_change_password"]
    # een leverancier kan niet in het interne portaal, en omgekeerd
    assert client.get("/api/auth/me", headers=s).status_code == 401
    assert client.get("/api/leverancier/me", headers=admin_headers).status_code == 401
    assert client.post("/api/leveringen/logins", headers=admin_headers,
                       json={"supplier_num": "9999", "email": "x@y.be"}).status_code == 400
    assert client.post("/api/leveringen/logins", headers=admin_headers,
                       json={"supplier_num": "1001", "email": "jan@silver.de"}).status_code == 409


def test_login_lockout_and_password_change(client, admin_headers):
    s, pw = _supplier(client, admin_headers)
    r = client.post("/api/leverancier/wachtwoord", headers=s, json={"current": pw, "new": "een-nieuw-wachtwoord"})
    assert r.status_code == 200 and not r.json()["must_change_password"]
    for _ in range(5):
        assert client.post("/api/leverancier/login", data={"username": "jan@silver.de", "password": "fout"}).status_code == 401
    assert client.post("/api/leverancier/login",
                       data={"username": "jan@silver.de", "password": "een-nieuw-wachtwoord"}).status_code == 429


def test_booking_flow_capacity_and_planning(client, admin_headers):
    h = admin_headers
    g1, g3 = _setup(client, h)
    s, _ = _supplier(client, h)
    orders = client.get("/api/leverancier/bestelbonnen", headers=s).json()
    assert [o["po_num"] for o in orders] == ["4500231", "4500244"] and orders[0]["lines"]

    day = _next_weekday(date.today())
    offer = client.get(f"/api/leverancier/slots?day={day}&pallets=20&containers=0", headers=s).json()
    assert [x["start"] for x in offer["slots"]] == ["07:00", "08:00", "10:00"]
    # zonder containers eerst de gewone poort, zodat de containerpoort vrij blijft
    assert offer["slots"][0]["gate"] == "Poort 1"

    book = {"day": str(day), "start": "07:00", "pallets": 20, "containers": 0, "po_nums": ["4500231"],
            "carrier": "Krause"}
    r = client.post("/api/leverancier/leveringen", headers=s, json=book)
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["gate"] == "Poort 1" and first["reference"].startswith("LS-")
    # tweede van 20 pal: Poort 1 is vol, dus Poort 3
    r = client.post("/api/leverancier/leveringen", headers=s, json=book)
    assert r.json()["gate"] == "Poort 3"
    # derde past nergens meer
    r = client.post("/api/leverancier/leveringen", headers=s, json=book)
    assert r.status_code == 409
    # een container kan enkel aan poort 3, die nog 2 containerplaatsen heeft
    r = client.post("/api/leverancier/leveringen", headers=s,
                    json={**book, "pallets": 0, "containers": 1, "start": "08:00"})
    assert r.json()["gate"] == "Poort 3"
    # bestelbon van een andere leverancier mag niet
    assert client.post("/api/leverancier/leveringen", headers=s,
                       json={**book, "start": "10:00", "po_nums": ["4500250"]}).status_code == 400
    orders = client.get("/api/leverancier/bestelbonnen", headers=s).json()
    assert len(orders[0]["booked_in"]) == 3

    plan = client.get(f"/api/leveringen/dag?day={day}", headers=h).json()
    assert plan["totals"]["deliveries"] == 3 and plan["totals"]["pallets"] == 40
    # verplaatsen naar een volle poort vraagt bevestiging (force)
    r = client.put(f"/api/leveringen/{first['id']}", headers=h, json={"gate_id": g3["id"]})
    assert r.status_code == 409
    r = client.put(f"/api/leveringen/{first['id']}", headers=h, json={"gate_id": g3["id"], "force": True})
    assert r.status_code == 200 and r.json()["gate"] == "Poort 3"
    r = client.put(f"/api/leveringen/{first['id']}", headers=h, json={"status": "gelost"})
    assert r.json()["arrived_at"] and r.json()["unloaded_at"] and r.json()["updated_by"] == "Admin"

    # annuleren door de leverancier geeft de plaats vrij
    mine = client.get("/api/leverancier/leveringen", headers=s).json()
    planned = [d for d in mine if d["status"] == "gepland"]
    assert client.post(f"/api/leverancier/leveringen/{planned[0]['id']}/annuleren", headers=s).json()["status"] == "geannuleerd"
    assert client.post(f"/api/leverancier/leveringen/{first['id']}/annuleren", headers=s).status_code == 400

    # een andere leverancier ziet en annuleert die leveringen niet
    s2, _ = _supplier(client, h, email="info@karton.be", num="1002")
    assert client.get("/api/leverancier/leveringen", headers=s2).json() == []
    assert client.post(f"/api/leverancier/leveringen/{planned[1]['id']}/annuleren", headers=s2).status_code == 404


def test_closed_days_weekend_and_notice(client, admin_headers):
    h = admin_headers
    _setup(client, h)
    s, _ = _supplier(client, h)
    day = _next_weekday(date.today(), 3)
    sat = _next_weekday(date.today(), 6)
    cfg = client.get("/api/leveringen/instellingen", headers=h).json()
    client.put("/api/leveringen/instellingen", headers=h, json={**cfg, "closed_days": f"{day} Inventaris"})
    assert client.get(f"/api/leverancier/slots?day={day}&pallets=1", headers=s).json()["closed"] == "Inventaris"
    assert client.get(f"/api/leverancier/slots?day={sat}&pallets=1", headers=s).json()["closed"]
    assert client.get(f"/api/leverancier/slots?day={date.today() + timedelta(days=200)}&pallets=1",
                      headers=s).json()["closed"]
    days = client.get("/api/leverancier/dagen", headers=s).json()
    assert any(d["closed"] == "Inventaris" for d in days)


def test_min_notice(session_factory):
    with session_factory() as db:
        db.add(slots.DockGate(name="P1", max_pallets=10))
        db.add(slots.DockConfig(id=1, day_start="07:00", day_end="09:00", slot_minutes=60, breaks="",
                                weekdays="1,2,3,4,5,6,7", min_notice_hours=12))
        db.commit()
        today = date.today()
        now = datetime.combine(today, datetime.min.time()).replace(hour=20)
        tomorrow = today + timedelta(days=1)
        res = slots.slots_for_supplier(db, tomorrow, 1, 0, now=now)
        assert [x["available"] for x in res["slots"]] == [False, True]
        assert res["slots"][0]["reason"] == "Te kort op voorhand"
