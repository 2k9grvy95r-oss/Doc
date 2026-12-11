import io
import json

import docx
import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def archive_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHIVE_DIR", str(tmp_path / "archief"))
    get_settings.cache_clear()
    yield tmp_path / "archief"
    get_settings.cache_clear()


def _docx(text: str) -> bytes:
    d = docx.Document()
    d.add_paragraph(text)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _upload(client, headers, files, doc_type="cmr", department="", links=()):
    return client.post("/api/archive/docs", headers=headers,
                       data={"doc_type": doc_type, "department": department, "links": json.dumps(list(links))},
                       files=[("files", f) for f in files])


def test_upload_search_versions_and_log(client, user_headers, archive_dir):
    r = _upload(client, user_headers, [("CMR 18233.docx", _docx("Ontvanger Delhaize Zellik, 3 paletten")),
                                       ("lading.jpg", b"\xff\xd8\xff fake jpg")],
                links=[{"kind": "zending", "key": "18233"}, {"kind": "klant", "key": "1200", "label": "Delhaize"}])
    assert r.status_code == 201, r.text
    cmr, photo = r.json()
    assert cmr["title"] == "CMR 18233" and cmr["latest"]["version"] == 1
    assert {(x["kind"], x["key"]) for x in cmr["links"]} == {("zending", "18233"), ("klant", "1200")}
    assert len(list(archive_dir.rglob("*"))) == 4  # 2 mappen + 2 bestanden

    # Zoeken in de tekst van het document, in koppelingen en met filters.
    hits = client.get("/api/archive/docs?q=zellik", headers=user_headers).json()
    assert [h["id"] for h in hits["items"]] == [cmr["id"]]
    hits = client.get("/api/archive/docs?q=delhaize", headers=user_headers).json()
    assert hits["total"] == 2  # tekst van de CMR + label van de klant bij de foto
    assert client.get("/api/archive/docs?kind=zending&key=18233&doc_type=cmr", headers=user_headers).json()["total"] == 2
    assert client.get("/api/archive/docs?kind=zending&key=999", headers=user_headers).json()["total"] == 0
    assert client.get("/api/archive/docs?department=magazijn", headers=user_headers).json()["total"] == 0

    # Nieuwe versie; de oude blijft op te halen.
    r = client.post(f"/api/archive/docs/{cmr['id']}/versions", headers=user_headers,
                    files={"file": ("CMR 18233 ondertekend.docx", _docx("Ondertekend door ontvanger"))})
    d = r.json()
    assert [v["version"] for v in d["versions"]] == [2, 1]
    old = client.get(f"/api/archive/docs/{cmr['id']}/versions/{d['versions'][1]['id']}/file", headers=user_headers)
    assert "Zellik" in "\n".join(p.text for p in docx.Document(io.BytesIO(old.content)).paragraphs)
    assert client.get("/api/archive/docs?q=zellik", headers=user_headers).json()["total"] == 0  # enkel laatste versie
    assert client.get("/api/archive/docs?q=ondertekend", headers=user_headers).json()["total"] == 1

    assert client.patch(f"/api/archive/docs/{cmr['id']}", json={"department": "verkoop"},
                        headers=user_headers).status_code == 403  # hoort niet bij Verkoop
    client.patch(f"/api/archive/docs/{cmr['id']}", json={"title": "CMR Delhaize"}, headers=user_headers)
    client.put(f"/api/archive/docs/{cmr['id']}/links", json=[{"kind": "order", "key": "55102"}], headers=user_headers)
    d = client.get(f"/api/archive/docs/{cmr['id']}", headers=user_headers).json()
    assert d["title"] == "CMR Delhaize" and [x["key"] for x in d["links"]] == ["55102"]
    actions = [a["action"] for a in d["log"]]
    assert {"opgeladen", "nieuwe versie", "gedownload", "gewijzigd", "koppelingen"} <= set(actions)

    assert client.delete(f"/api/archive/docs/{photo['id']}", headers=user_headers).status_code == 204
    assert client.get(f"/api/archive/docs/{photo['id']}", headers=user_headers).status_code == 404
    assert client.get("/api/archive/docs", headers=user_headers).json()["total"] == 1


def test_same_file_is_stored_once_and_scripts_are_refused(client, user_headers, archive_dir):
    _upload(client, user_headers, [("a.pdf", b"%PDF-1.4 zelfde")])
    _upload(client, user_headers, [("b.pdf", b"%PDF-1.4 zelfde")])
    assert len([p for p in archive_dir.rglob("*") if p.is_file()]) == 1
    assert _upload(client, user_headers, [("virus.exe", b"MZ")]).status_code == 400
    assert _upload(client, user_headers, [("x.pdf", b"%PDF")], doc_type="onbekend").status_code == 400
    assert _upload(client, user_headers, [("x.pdf", b"%PDF")], links=[{"kind": "fout", "key": "1"}]).status_code == 400


def test_archive_feature_can_be_switched_off(client, user_headers, admin_headers):
    client.put("/api/features/group", json={"group": "*", "feature": "archief", "enabled": False}, headers=admin_headers)
    assert client.get("/api/archive/docs", headers=user_headers).status_code == 403


def test_documents_of_a_department_are_only_for_its_members(client, user_headers, admin_headers):
    assert _upload(client, user_headers, [("a.pdf", b"%PDF a")], department="boekhouding").status_code == 403
    _upload(client, admin_headers, [("factuur.pdf", b"%PDF f")], doc_type="factuur", department="boekhouding")
    _upload(client, admin_headers, [("algemeen.pdf", b"%PDF g")], doc_type="ander", department="")
    titles = lambda h: [d["title"] for d in client.get("/api/archive/docs", headers=h).json()["items"]]
    assert titles(user_headers) == ["algemeen"]
    assert sorted(titles(admin_headers)) == ["algemeen", "factuur"]

    m = client.get("/api/features/matrix", headers=admin_headers).json()
    assert "afd_boekhouding" in [d["key"] for d in m["departments"]]
    uid = next(u["id"] for u in m["users"] if u["name"] == "Gebruiker")
    assert m["users"][[u["id"] for u in m["users"]].index(uid)]["inherited"]["afd_boekhouding"] is False
    client.put("/api/features/user", json={"user_id": uid, "feature": "afd_boekhouding", "enabled": True},
               headers=admin_headers)
    assert sorted(titles(user_headers)) == ["algemeen", "factuur"]


def test_import_network_folder(client, session_factory, user_headers, tmp_path):
    from app.archive_import import import_folder

    src = tmp_path / "CMR"
    (src / "Delhaize").mkdir(parents=True)
    (src / "Colruyt").mkdir()
    (src / "Delhaize" / "cmr 1.pdf").write_bytes(b"%PDF een")
    (src / "Colruyt" / "cmr 2.pdf").write_bytes(b"%PDF twee")
    (src / "Thumbs.db").write_bytes(b"x")
    (src / "~$tijdelijk.docx").write_bytes(b"x")
    (src / "setup.exe").write_bytes(b"MZ")

    r = import_folder(session_factory, str(src), "cmr", "", link_kind="klant", dry_run=True, log=lambda *_: None)
    assert (r.new, len(r.skipped)) == (2, 3)
    assert client.get("/api/archive/docs", headers=user_headers).json()["total"] == 0  # proef bewaart niets

    r = import_folder(session_factory, str(src), "cmr", "", link_kind="klant", log=lambda *_: None)
    assert r.new == 2 and not r.errors
    docs = client.get("/api/archive/docs?kind=klant&key=Delhaize", headers=user_headers).json()["items"]
    assert [d["title"] for d in docs] == ["cmr 1"] and docs[0]["source_path"].endswith("cmr 1.pdf")
    assert docs[0]["created_by"] == "overzetting"

    # Opnieuw starten: niets dubbel; een gewijzigd bestand wordt een nieuwe versie.
    (src / "Colruyt" / "cmr 2.pdf").write_bytes(b"%PDF twee ondertekend")
    r = import_folder(session_factory, str(src), "cmr", "", link_kind="klant", log=lambda *_: None)
    assert (r.new, r.versions, r.unchanged) == (0, 1, 1)
    assert (src / "Colruyt" / "cmr 2.pdf").exists()  # bron blijft staan


def test_import_folder_from_screen(client, admin_headers, user_headers, tmp_path):
    import time

    share = tmp_path / "share"
    (share / "1200").mkdir(parents=True)
    (share / "1200" / "CMR 1.pdf").write_bytes(b"%PDF-1.4 fake")
    (share / "los.txt").write_text("hallo")
    body = {"folder": str(share), "doc_type": "cmr", "department": "vervoer", "link_kind": "klant", "dry_run": False}
    assert client.post("/api/archive/import-folder", headers=user_headers, json=body).status_code == 403
    bad = client.post("/api/archive/import-folder", headers=admin_headers, json={**body, "folder": str(tmp_path / "nee")})
    assert bad.status_code == 400 and "vindt de map" in bad.json()["detail"]
    r = client.post("/api/archive/import-folder", headers=admin_headers, json=body)
    assert r.status_code == 202, r.text
    # Wachten zonder verzoeken: de testdatabank is één gedeelde SQLite-verbinding, en een verzoek
    # tijdens de overzetting zou die tegelijk met de achtergrondtaak gebruiken.
    from app.routes import archive as archive_routes

    for _ in range(200):
        if not archive_routes._import_state.running:
            break
        time.sleep(0.05)
    state = client.get("/api/archive/import-folder", headers=admin_headers).json()
    assert (state["new"], state["errors"], state["failed"], state["skipped"]) == (2, [], "", []), state
    docs = client.get("/api/archive/docs", headers=admin_headers, params={"kind": "klant", "key": "1200"}).json()
    assert [d["title"] for d in docs["items"]] == ["CMR 1"]


def test_key_from_name():
    from app.archive import key_from_name

    known = {"DEMO-1001": "DEMO-1001", "10234": "10234"}
    assert key_from_name("DEMO-1001.jpg", known) == "DEMO-1001"
    assert key_from_name("demo-1001.JPG", known) == "DEMO-1001"
    assert key_from_name("10234 (2).png", known) == "10234"
    assert key_from_name("10234_achter.png", known) == "10234"
    assert key_from_name("99999.jpg", known) is None
    assert key_from_name("99999.jpg", None) == "99999"


def test_upload_links_article_from_filename(client, user_headers):
    m = client.post("/api/archive/match-names", headers=user_headers,
                    json={"kind": "artikel", "names": ["DEMO-1001.jpg", "onbekend.jpg"]}).json()
    assert m["checked"] and m["keys"] == {"DEMO-1001.jpg": "DEMO-1001", "onbekend.jpg": None}
    r = client.post("/api/archive/docs", headers=user_headers,
                    data={"doc_type": "foto", "links": "[]", "link_from_name": "artikel"},
                    files=[("files", ("DEMO-1001.jpg", b"\xff\xd8\xff a")), ("files", ("onbekend.jpg", b"\xff\xd8\xff b"))])
    assert r.status_code == 201, r.text
    assert [d["links"] for d in r.json()] == [[{"kind": "artikel", "key": "DEMO-1001", "label": ""}], []]


def test_import_folder_links_article_from_filename(session_factory, tmp_path):
    from app.archive_import import import_folder

    share = tmp_path / "Thumbnail"
    share.mkdir()
    (share / "10234.jpg").write_bytes(b"\xff\xd8\xff 1")
    (share / "10234_2.jpg").write_bytes(b"\xff\xd8\xff 2")
    (share / "weg.jpg").write_bytes(b"\xff\xd8\xff 3")
    (share / "weg2.jpg").write_bytes(b"\xff\xd8\xff 4")
    r = import_folder(session_factory, str(share), "foto", link_kind="artikel", link_from="naam",
                      known={"10234": "10234"}, log=lambda _: None,
                      name_keys={"weg2.jpg": "10234"})
    assert r.new == 4 and r.unlinked == [str(share / "weg.jpg")]
    from app.models import ArchiveLink
    with session_factory() as s:
        assert sorted(x.key for x in s.query(ArchiveLink).all()) == ["10234", "10234", "10234"]


def test_suggestions_for_typos():
    from app.archive import key_from_name, suggest_key

    known = {k: k for k in ["PA03090", "VA01356", "ZK0118", "PA0375", "SP04160", "PA00218", "HY00028"]}
    assert key_from_name("hy00028.jpg", known) == "HY00028"
    assert key_from_name("PA00218  .jpg", known) == "PA00218"
    assert key_from_name("sp04160_2.jpg", known) == "SP04160"
    assert key_from_name("demo-1001_2.jpg", {"DEMO-1001": "DEMO-1001"}) == "DEMO-1001"
    assert suggest_key("pao3090.jpg", known) == "PA03090"
    assert suggest_key("VAO1356.jpg", known) == "VA01356"
    assert suggest_key("ZKk0118.jpg", known) == "ZK0118"
    assert key_from_name("PA0375_.jpg", known) == "PA0375"
    assert suggest_key("HY00848.jpg", known) is None


def test_same_name_and_identical_version(client, user_headers):
    r = _upload(client, user_headers, [("Fiche PP.pdf", b"%PDF-1.4 v1")], doc_type="technische_fiche")
    doc = r.json()[0]
    m = client.post("/api/archive/same-name", headers=user_headers, json={"names": ["fiche pp.pdf", "ander.pdf"]}).json()
    assert list(m) == ["fiche pp.pdf"] and m["fiche pp.pdf"][0]["id"] == doc["id"]
    same = client.post(f"/api/archive/docs/{doc['id']}/versions", headers=user_headers,
                       files={"file": ("Fiche PP.pdf", b"%PDF-1.4 v1")})
    assert same.status_code == 201 and len(same.json()["versions"]) == 1
    new = client.post(f"/api/archive/docs/{doc['id']}/versions", headers=user_headers,
                      files={"file": ("Fiche PP.pdf", b"%PDF-1.4 v2")})
    assert [v["version"] for v in new.json()["versions"]] == [2, 1]
