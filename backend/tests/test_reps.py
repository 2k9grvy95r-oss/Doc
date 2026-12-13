import urllib.parse
from datetime import date

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.models import ArchiveDoc, ArchiveLink, ArchiveVersion, FeatureGrant
from app.routes import auth_ms


@pytest.fixture
def rep(client, session_factory, admin_headers, user_headers):
    """Gebruiker 2 hoort bij Vertegenwoordigers en is vertegenwoordiger 12 (Jan Janssens in de demo)."""
    with session_factory() as s:
        s.add(FeatureGrant(subject_type="user", subject="2", feature="afd_vertegenwoordigers", enabled=True))
        s.commit()
    r = client.patch("/api/users/2", json={"sales_rep": "12", "sales_scope": "own"}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["sales_rep"] == "12"
    return user_headers


def test_only_for_members(client, user_headers):
    assert client.get("/api/vertegenwoordigers/vandaag", headers=user_headers).status_code == 403


def test_admin_sees_reps_list(client, admin_headers):
    r = client.get("/api/vertegenwoordigers/lijst", headers=admin_headers)
    assert sorted(x["name"] for x in r.json()) == ["Els Peeters", "Jan Janssens"]


def test_rep_sees_only_own_customers(client, rep, admin_headers):
    me = client.get("/api/vertegenwoordigers/ik", headers=rep).json()
    assert me["rep_name"] == "Jan Janssens" and me["linked"] and not me["sees_all"]
    today = client.get("/api/vertegenwoordigers/vandaag", headers=rep).json()
    assert today["tiles"]["customers"] == 3 and today["tiles"]["quiet_customers"] == 1
    assert today["tiles"]["turnover_ytd"] > 0 and today["tiles"]["open_quotes"] == 3
    assert today["customers"][0]["name"] == "Traiteur De Smet" and today["customers"][0]["quiet"]
    names = [c["name"] for c in client.get("/api/vertegenwoordigers/klanten", headers=rep).json()]
    assert names == ["Bakkerij Peeters", "La Lorraine", "Traiteur De Smet"]
    assert [c["name"] for c in client.get("/api/vertegenwoordigers/klanten?q=lorr", headers=rep).json()] == ["La Lorraine"]
    assert client.get("/api/vertegenwoordigers/klanten/10480", headers=rep).status_code == 404
    card = client.get("/api/vertegenwoordigers/klanten/10452", headers=rep).json()
    assert card["customer"]["contacts"][0]["name"] == "Ann Peeters"
    assert card["prices"][0]["price"] == 18.4 and card["top_items"][0]["share"] > 0
    assert card["orders"][0]["is_open"] and card["quotes"][0]["is_open"]
    figures = client.get("/api/vertegenwoordigers/cijfers", headers=rep).json()
    assert len(figures["months"]) == 12 and len(figures["customers"]) == 3

    client.patch("/api/users/2", json={"sales_scope": "all"}, headers=admin_headers)
    assert len(client.get("/api/vertegenwoordigers/klanten", headers=rep).json()) == 5
    client.patch("/api/users/2", json={"sales_scope": "own", "sales_rep": ""}, headers=admin_headers)
    assert client.get("/api/vertegenwoordigers/klanten", headers=rep).json() == []
    assert client.patch("/api/users/2", json={"sales_rep": "abc"}, headers=admin_headers).status_code == 422


def test_visit_report_with_actions_and_photo(client, rep, admin_headers):
    today = date.today().isoformat()
    r = client.post("/api/vertegenwoordigers/verslagen", headers=rep, json={
        "customer_num": "10452", "visit_date": today, "contact": "Ann Peeters", "note": "Wil composteerbare zakken testen",
        "actions": [{"title": "Staal sturen", "assignee_id": 1, "due_date": today},
                    {"title": "Terugbellen", "assignee_id": 2}]})
    assert r.status_code == 201, r.text
    report = r.json()
    assert report["customer_name"] == "Bakkerij Peeters" and len(report["actions"]) == 2
    assert client.post("/api/vertegenwoordigers/verslagen", headers=rep, json={
        "customer_num": "10480", "visit_date": today}).status_code == 404  # niet zijn klant

    # De collega ziet de actie bij zijn acties, met een teller tot hij ze gezien heeft.
    assert client.get("/api/acties/teller", headers=admin_headers).json() == {"open": 1, "new": 1}
    mine = client.get("/api/acties", headers=admin_headers).json()
    assert [a["title"] for a in mine] == ["Staal sturen"] and mine[0]["created_by"] == "Gebruiker"
    client.post("/api/acties/gezien", headers=admin_headers)
    assert client.get("/api/acties/teller", headers=admin_headers).json() == {"open": 1, "new": 0}
    given = client.get("/api/acties?which=gegeven", headers=rep).json()
    assert [a["title"] for a in given] == ["Staal sturen"]
    r = client.patch(f"/api/acties/{mine[0]['id']}", json={"status": "klaar"}, headers=admin_headers)
    assert r.json()["status"] == "klaar" and r.json()["done_at"]
    assert client.patch(f"/api/acties/{mine[0]['id']}", json={"assignee_id": 2}, headers=admin_headers).status_code == 403
    assert client.get("/api/acties/teller", headers=admin_headers).json()["open"] == 0

    files = {"files": ("staal.jpg", b"\xff\xd8\xff fake jpeg", "image/jpeg")}
    r = client.post(f"/api/vertegenwoordigers/verslagen/{report['id']}/fotos", headers=rep, files=files)
    assert r.status_code == 201, r.text
    photo = r.json()["photos"][0]
    assert client.get(f"/api/vertegenwoordigers/fotos/{photo['id']}", headers=rep).content.startswith(b"\xff\xd8")
    bad = {"files": ("x.exe", b"MZ", "application/octet-stream")}
    assert client.post(f"/api/vertegenwoordigers/verslagen/{report['id']}/fotos", headers=rep, files=bad).status_code == 400
    card = client.get("/api/vertegenwoordigers/klanten/10452", headers=rep).json()
    assert card["visits"][0]["note"] == "Wil composteerbare zakken testen" and len(card["visits"][0]["photos"]) == 1


def test_documents_of_bought_articles(client, rep, session_factory):
    with session_factory() as s:
        for title, dept, key in [("DoC bakje", "", "DEMO-1001"), ("Intern", "boekhouding", "DEMO-1001"),
                                 ("Ander artikel", "", "NIET-GEKOCHT")]:
            d = ArchiveDoc(title=title, doc_type="doc", department=dept, created_by="x", deleted=False)
            d.versions.append(ArchiveVersion(version=1, filename=f"{title}.pdf", media_type="application/pdf", size=1,
                                             sha256="0" * 64, uploaded_by="x"))
            d.links.append(ArchiveLink(kind="artikel", key=key))
            s.add(d)
        s.commit()
    card = client.get("/api/vertegenwoordigers/klanten/10452", headers=rep).json()
    assert [d["title"] for d in card["documents"]] == ["DoC bakje"]


@pytest.fixture
def ms_config(monkeypatch):
    monkeypatch.setenv("MS_LOGIN_TENANT_ID", "11111111-2222-3333-4444-555555555555")
    monkeypatch.setenv("MS_LOGIN_CLIENT_ID", "client-1")
    monkeypatch.setenv("MS_LOGIN_CLIENT_SECRET", "geheim")
    monkeypatch.setenv("MS_LOGIN_REDIRECT_URI", "https://vertegenwoordigers.voorbeeld.be/api/auth/microsoft/callback")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _ms_login(client, claims_extra=None, email="nieuw@ace.be"):
    r = client.get("/api/auth/microsoft/start?app=rep", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("https://login.microsoftonline.com/")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(r.headers["location"]).query)
    assert query["code_challenge_method"] == ["S256"]
    cookie = r.cookies.get(auth_ms.COOKIE)
    saved = jwt.decode(cookie, get_settings().secret_key, algorithms=["HS256"])
    claims = {"aud": "client-1", "tid": "11111111-2222-3333-4444-555555555555", "nonce": saved["nonce"],
              "exp": 9999999999, "preferred_username": email, "name": "Nieuwe Vertegenwoordiger", **(claims_extra or {})}
    app.dependency_overrides[auth_ms.get_exchange] = lambda: (lambda code, verifier: claims)
    client.cookies.set(auth_ms.COOKIE, cookie)
    r = client.get(f"/api/auth/microsoft/callback?code=abc&state={query['state'][0]}", follow_redirects=False)
    return urllib.parse.parse_qs(urllib.parse.urlparse(r.headers["location"]).fragment)


def test_microsoft_login(client, ms_config):
    assert client.get("/api/auth/microsoft/config").json() == {"enabled": True}
    frag = _ms_login(client)
    token = frag["token"][0]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["email"] == "nieuw@ace.be" and me["auth_source"] == "ad"
    # Bestaand account wordt herkend aan het e-mailadres (hoofdletters maken niet uit).
    frag = _ms_login(client, email="USER@test.be")
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {frag['token'][0]}"}).json()
    assert me["name"] == "Gebruiker"
    assert "fout" in _ms_login(client, {"tid": "andere-tenant-0000-0000-000000000000"})
    assert "fout" in _ms_login(client, {"aud": "andere-app"})


def test_remote_app_needs_remote_access(client, rep, admin_headers, ms_config):
    from app.rep_main import app as rep_app

    from app.db import get_db

    remote = TestClient(rep_app)
    rep_app.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    try:
        assert remote.get("/api/vertegenwoordigers/vandaag", headers=rep).status_code == 403
        client.patch("/api/users/2", json={"remote_access": True}, headers=admin_headers)
        assert remote.get("/api/vertegenwoordigers/vandaag", headers=rep).status_code == 200
        assert remote.post("/api/auth/login", data={"username": "user@test.be", "password": "x"}).status_code in (404, 405)
        assert remote.get("/api/archive/docs", headers=rep).status_code == 404
    finally:
        rep_app.dependency_overrides.pop(get_db, None)
