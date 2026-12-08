def test_login_wrong_password(client):
    r = client.post("/api/auth/login", data={"username": "admin@test.be", "password": "fout"})
    assert r.status_code == 401


def test_login_is_case_insensitive_on_email(client):
    r = client.post("/api/auth/login", data={"username": " Admin@Test.be ", "password": "geheim-wachtwoord"})
    assert r.status_code == 200


def test_me(client, user_headers):
    r = client.get("/api/auth/me", headers=user_headers)
    assert r.status_code == 200
    assert r.json()["email"] == "user@test.be"
    assert r.json()["is_admin"] is False


def test_requires_login(client):
    assert client.get("/api/articles").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer onzin"}).status_code == 401


def test_only_admin_creates_users(client, admin_headers, user_headers):
    new = {"email": "nieuw@test.be", "name": "Nieuw", "password": "lang-genoeg-123"}
    assert client.post("/api/users", json=new, headers=user_headers).status_code == 403
    r = client.post("/api/users", json=new, headers=admin_headers)
    assert r.status_code == 201
    assert client.post("/api/users", json=new, headers=admin_headers).status_code == 409
    assert client.post("/api/auth/login", data={"username": "nieuw@test.be", "password": "lang-genoeg-123"}).status_code == 200
