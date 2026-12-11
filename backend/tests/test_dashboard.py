from app.models import User
from app.routes import dashboard


def _login(client, session_factory, email, groups="[]"):
    from app.security import hash_password

    with session_factory() as db:
        db.add(User(email=email, name=email, password_hash=hash_password("geheim123"), is_active=True, ad_groups=groups))
        db.commit()
    r = client.post("/api/auth/login", data={"username": email, "password": "geheim123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_articles_without_doc_per_group(client, user_headers):
    dashboard._cache.clear()
    tiles = client.get("/api/dashboard", headers=user_headers).json()
    assert tiles["zonder_doc"]["total"] == 3 and tiles["zonder_doc"]["without"] == 3
    assert tiles["zonder_doc"]["groups"][0] == {"code": "VERP", "name": "Verpakking", "total": 3, "without": 3}

    # Een dossier met een leveranciers-DoC dekt zijn artikels.
    d = client.post("/api/dossiers", json={"supplier_name": "X", "name": "Bakjes"}, headers=user_headers).json()
    client.post(f"/api/dossiers/{d['id']}/items", json={"item_num": "DEMO-1001"}, headers=user_headers)
    tiles = client.get("/api/dashboard", headers=user_headers).json()
    assert tiles["zonder_doc"]["without"] == 3  # nog geen DoC opgeladen
    client.post(f"/api/dossiers/{d['id']}/documents", headers=user_headers,
                files=[("files", ("doc.pdf", b"%PDF", "application/pdf"))])
    tiles = client.get("/api/dashboard", headers=user_headers).json()
    assert tiles["zonder_doc"]["without"] == 2
    items = client.get("/api/dashboard/zonder-doc?group=VERP", headers=user_headers).json()
    assert [i["item_num"] for i in items["items"]] == ["DEMO-1002", "DEMO-2001"]
    assert items["items"][0]["description"] == "PET folie 40 micron"


def test_features_per_group_and_user(client, session_factory, admin_headers):
    kwal = _login(client, session_factory, "kwal@x.be", groups='["Kwaliteit"]')
    aankoop = _login(client, session_factory, "aank@x.be", groups='["Aankoop"]')
    mine = client.get("/api/features/me", headers=kwal).json()
    assert all(v for k, v in mine.items() if not k.startswith("afd_"))  # standaard alles aan
    assert not any(v for k, v in mine.items() if k.startswith("afd_"))  # afdelingen standaard uit

    # Regelgeving enkel voor de groep Kwaliteit.
    client.put("/api/features/group", json={"group": "*", "feature": "regelgeving", "enabled": False}, headers=admin_headers)
    client.put("/api/features/group", json={"group": "kwaliteit", "feature": "regelgeving", "enabled": True},
               headers=admin_headers)
    assert client.get("/api/features/me", headers=kwal).json()["regelgeving"] is True
    assert client.get("/api/features/me", headers=aankoop).json()["regelgeving"] is False
    assert client.get("/api/regulations", headers=aankoop).status_code == 403
    assert client.get("/api/regulations", headers=kwal).status_code == 200

    # Eigen keuze per gebruiker wint van de groep, en kan terug weg.
    m = client.get("/api/features/matrix", headers=admin_headers).json()
    uid = next(u["id"] for u in m["users"] if u["name"] == "aank@x.be")
    client.put("/api/features/user", json={"user_id": uid, "feature": "regelgeving", "enabled": True}, headers=admin_headers)
    assert client.get("/api/features/me", headers=aankoop).json()["regelgeving"] is True
    client.put("/api/features/user", json={"user_id": uid, "feature": "regelgeving", "enabled": None}, headers=admin_headers)
    assert client.get("/api/features/me", headers=aankoop).json()["regelgeving"] is False

    m = client.get("/api/features/matrix", headers=admin_headers).json()
    assert [g["group"] for g in m["groups"]] == ["*", "kwaliteit"]
    assert {k for k, v in m["groups"][1]["values"].items() if v} == {"regelgeving"}
    assert "Aankoop" in m["known_groups"]
    assert client.get("/api/features/matrix", headers=kwal).status_code == 403

    # Dashboard toont geen tegel voor een functie die uit staat.
    client.put("/api/features/group", json={"group": "*", "feature": "zonder_doc", "enabled": False}, headers=admin_headers)
    assert "zonder_doc" not in client.get("/api/dashboard", headers=aankoop).json()
    assert client.delete("/api/features/group/kwaliteit", headers=admin_headers).status_code == 200


def test_own_dashboard_layout_is_saved_per_user(client, user_headers, admin_headers):
    assert client.get("/api/dashboard/mijn", headers=user_headers).json() == {"layout": None}
    r = client.put("/api/dashboard/mijn", headers=user_headers, json={"layout": ["kw_vragen", "fact_te_keuren", "kw_vragen", " "]})
    assert r.json() == {"layout": ["kw_vragen", "fact_te_keuren"]}
    assert client.get("/api/dashboard/mijn", headers=user_headers).json() == {"layout": ["kw_vragen", "fact_te_keuren"]}
    # Een andere gebruiker heeft zijn eigen dashboard.
    assert client.get("/api/dashboard/mijn", headers=admin_headers).json() == {"layout": None}
    client.put("/api/dashboard/mijn", headers=user_headers, json={"layout": []})
    assert client.get("/api/dashboard/mijn", headers=user_headers).json() == {"layout": []}
