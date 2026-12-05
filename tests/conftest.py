"""Test setup: a SEPARATE database (default: <your db name>'s server, schema `notes_test`)."""

import os
import uuid

from dotenv import dotenv_values
from sqlalchemy.engine import make_url


def _resolve_test_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    dev_url = os.environ.get("DATABASE_URL") or dotenv_values(".env").get("DATABASE_URL")
    if not dev_url:
        raise RuntimeError("Set TEST_DATABASE_URL (or DATABASE_URL in .env) to run the tests.")
    return make_url(dev_url).set(database="notes_test").render_as_string(hide_password=False)


TEST_DATABASE_URL = _resolve_test_url()

# Safety guard: never run (and wipe tables) on anything that isn't clearly a test DB.
_db_name = make_url(TEST_DATABASE_URL).database or ""
if not _db_name.endswith("_test"):
    raise RuntimeError(f"Refusing to run tests on database {_db_name!r}: name must end with '_test'.")

# Environment variables beat .env in pydantic-settings, so the app now uses the test DB.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("JWT_SECRET", "test-secret")

import pytest  
from fastapi.testclient import TestClient  
from sqlalchemy import delete 

import app.models  
from app.database import Base, SessionLocal, engine  
from app.main import app  
from app.models import Note, Tag, User, note_tags 


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture(autouse=True)
def _clean_tables():
    """Empty every table after each test so tests are independent."""
    yield
    with SessionLocal() as db:
        for table in (note_tags, Note.__table__, Tag.__table__, User.__table__):
            db.execute(delete(table))
        db.commit()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def _make_user_headers(client: TestClient, name: str) -> dict[str, str]:
    email = f"{name}-{uuid.uuid4().hex[:8]}@example.com"
    password = "password123"
    assert client.post(
        "/auth/register", json={"email": email, "name": name, "password": password}
    ).status_code == 201
    login = client.post("/auth/login", data={"username": email, "password": password})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture
def user_a(client) -> dict[str, str]:
    return _make_user_headers(client, "alice")


@pytest.fixture
def user_b(client) -> dict[str, str]:
    return _make_user_headers(client, "bob")