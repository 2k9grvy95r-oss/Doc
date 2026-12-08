import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-long-enough-1234567890")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db, get_session_factory
from app.main import app
from app.models import User
from app.security import hash_password


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def client(session_factory):
    def _get_db():
        with session_factory() as s:
            yield s

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    with session_factory() as s:
        s.add(User(email="admin@test.be", name="Admin", password_hash=hash_password("geheim-wachtwoord"), is_admin=True))
        s.add(User(email="user@test.be", name="Gebruiker", password_hash=hash_password("ander-wachtwoord")))
        s.commit()
    yield TestClient(app)
    app.dependency_overrides.clear()


def login(client, email, password):
    r = client.post("/api/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def admin_headers(client):
    return login(client, "admin@test.be", "geheim-wachtwoord")


@pytest.fixture
def user_headers(client):
    return login(client, "user@test.be", "ander-wachtwoord")
