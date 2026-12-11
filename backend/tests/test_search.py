from test_invoices import setup, ubl, upload  # noqa: F401  (fixture en hulpfuncties)


def groups(client, headers, q):
    r = client.get("/api/zoeken", params={"q": q}, headers=headers)
    assert r.status_code == 200, r.text
    return {g["kind"]: g["items"] for g in r.json()["groups"]}


def test_short_query_returns_nothing(client, user_headers):
    assert client.get("/api/zoeken?q=a", headers=user_headers).json() == {"groups": [], "warnings": []}


def test_invoices_only_for_own_approver(client, admin_headers, setup):
    inv = upload(client, admin_headers, ubl()).json()
    # An keurt leverancier 1001 goed en vindt de factuur; Tom niet.
    assert [x["id"] for x in groups(client, setup["an"], "2026-88412")["factuur"]] == [inv["id"]]
    assert "factuur" not in groups(client, setup["tom"], "2026-88412")
    # De inboeker (beheerder) vindt alles.
    assert [x["id"] for x in groups(client, admin_headers, "2026-88412")["factuur"]] == [inv["id"]]


def test_articles_and_dossiers(client, admin_headers):
    client.post("/api/dossiers", headers=admin_headers, json={"supplier_name": "Silver Plastics", "supplier_num": "1001", "name": "PP"})
    found = groups(client, admin_headers, "Silver")
    assert found["dossier"][0]["title"] == "Silver Plastics · PP"
    assert groups(client, admin_headers, "DEMO-1001")["artikel"][0]["id"] == "DEMO-1001"
