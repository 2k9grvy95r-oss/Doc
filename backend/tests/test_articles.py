def test_search_demo(client, user_headers):
    r = client.get("/api/articles", params={"q": "pp"}, headers=user_headers)
    assert r.status_code == 200
    assert [a["item_num"] for a in r.json()] == ["DEMO-1001"]


def test_detail_demo(client, user_headers):
    r = client.get("/api/articles/DEMO-1001", headers=user_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["ean_codes"] == ["5400000000017"]
    spec = next(s for s in body["specifications"] if s["spec_id"] == "2")
    assert (spec["name"], spec["value"]) == ("Voedselgeschiktheid", "Wel voedselgeschikt")
    assert spec["values"]["fr"] == "Apte au contact alimentaire"
    assert body["packaging"]["unit"] == "DOOS"


def test_detail_not_found(client, user_headers):
    assert client.get("/api/articles/BESTAATNIET", headers=user_headers).status_code == 404


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["erp_mode"] == "demo"


def test_unknown_api_path_is_404_not_spa(client, tmp_path, monkeypatch):
    assert client.get("/api/bestaat-niet").status_code == 404
