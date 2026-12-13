import pytest

from app import ad
from app.config import get_settings
from app.main import app
from app.routes.auth import get_ad_authenticate


@pytest.fixture
def ad_on(client, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "ad_server", "ldap://dc")
    monkeypatch.setattr(settings, "ad_domain", "dmcorne.local")
    calls = []

    def fake(settings, login, password):
        calls.append(login)
        if password == "goed":
            return ad.AdUser(username="jan", name="Jan Peeters", email="jan@acepackaging.be", is_admin=False)
        return None

    app.dependency_overrides[get_ad_authenticate] = lambda: fake
    return calls


def test_split_login():
    assert ad.split_login("DMCORNE\\Jan", "dmcorne.local") == ("Jan@dmcorne.local", "Jan")
    assert ad.split_login("jan", "dmcorne.local") == ("jan@dmcorne.local", "jan")
    assert ad.split_login("jan@dmcorne.local", "dmcorne.local") == ("jan@dmcorne.local", "jan")
    assert ad.base_dn(type("S", (), {"ad_base_dn": "", "ad_domain": "dmcorne.local"})()) == "DC=dmcorne,DC=local"


def test_empty_password_never_reaches_ad():
    assert ad.authenticate(get_settings(), "jan", "") is None


def test_ad_login_creates_user_once(client, ad_on, admin_headers):
    assert client.get("/api/auth/config").json()["ad"] is True
    assert client.post("/api/auth/login", data={"username": "jan", "password": "fout"}).status_code == 401
    for _ in range(2):
        r = client.post("/api/auth/login", data={"username": "jan", "password": "goed"})
        assert r.status_code == 200
    users = client.get("/api/users", headers=admin_headers).json()
    jan = [u for u in users if u["auth_source"] == "ad"]
    assert len(jan) == 1 and jan[0]["name"] == "Jan Peeters" and jan[0]["username"] == "jan"
    # Beheerder schakelt Jan uit: dan kan hij niet meer binnen, ook al klopt zijn AD-wachtwoord.
    client.patch(f"/api/users/{jan[0]['id']}", json={"is_active": False}, headers=admin_headers)
    assert client.post("/api/auth/login", data={"username": "jan", "password": "goed"}).status_code == 401


def test_local_users_do_not_go_to_ad(client, ad_on):
    r = client.post("/api/auth/login", data={"username": "admin@test.be", "password": "geheim-wachtwoord"})
    assert r.status_code == 200 and ad_on == []


def test_admin_cannot_lock_himself_out(client, admin_headers):
    me = client.get("/api/auth/me", headers=admin_headers).json()
    r = client.patch(f"/api/users/{me['id']}", json={"is_admin": False}, headers=admin_headers)
    assert r.status_code == 400


class _FakeEntry:
    def __init__(self, dn, **attrs):
        self.entry_dn = dn
        self._attrs = attrs

    def __contains__(self, name):
        return name in self._attrs

    def __getitem__(self, name):
        return type("A", (), {"value": self._attrs[name]})()

    @property
    def cn(self):
        return type("A", (), {"value": self._attrs.get("cn")})()


def _fake_ldap(monkeypatch, *, bind_error=None, groups=()):
    """Een nep-domeincontroller: één gebruiker jan, lid van `groups`."""
    import ldap3

    class Conn:
        def __init__(self, server, **kw):
            self.entries = []

        def bind(self):
            if bind_error:
                raise bind_error

        def search(self, base, flt, attributes=None):
            if "sAMAccountName=" in flt:
                self.entries = [_FakeEntry("CN=Jan,DC=x", sAMAccountName="jan", displayName="Jan", mail="jan@x.be")]
            elif "member:" in flt:
                self.entries = [_FakeEntry(f"CN={g},DC=x", cn=g) for g in groups]
            elif "memberOf:" in flt:
                self.entries = [1] if any(f"CN={g},DC=x" in flt for g in groups) else []
            else:  # groep opzoeken op cn
                cn = flt.split("(cn=")[1].split(")")[0]
                self.entries = [_FakeEntry(f"CN={cn},DC=x", cn=cn)]

        def unbind(self):
            pass

    monkeypatch.setattr(ldap3, "Connection", Conn)


def _ad_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "ad_server", "ldap://dc")
    monkeypatch.setattr(settings, "ad_domain", "x.local")
    monkeypatch.setattr(settings, "ad_group", "DocApp-gebruikers")
    monkeypatch.setattr(settings, "ad_admin_group", "DocApp-beheerders")
    return settings


def test_wrong_password_is_a_refusal_not_an_outage(monkeypatch):
    from ldap3.core.exceptions import LDAPInvalidCredentialsResult

    _fake_ldap(monkeypatch, bind_error=LDAPInvalidCredentialsResult(result=49, description="invalidCredentials"))
    assert ad.authenticate(_ad_settings(monkeypatch), "jan", "fout") is None


def test_admin_group_alone_is_enough(monkeypatch):
    _fake_ldap(monkeypatch, groups=["DocApp-beheerders"])
    user = ad.authenticate(_ad_settings(monkeypatch), "jan", "goed")
    assert user is not None and user.is_admin


def test_user_needs_one_of_the_groups(monkeypatch):
    _fake_ldap(monkeypatch, groups=["Iets-anders"])
    assert ad.authenticate(_ad_settings(monkeypatch), "jan", "goed") is None
    _fake_ldap(monkeypatch, groups=["DocApp-gebruikers"])
    user = ad.authenticate(_ad_settings(monkeypatch), "jan", "goed")
    assert user is not None and not user.is_admin
