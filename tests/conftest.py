import pytest
from fastapi.testclient import TestClient

from app.db import connect, save_order
from app.main import app
from scripts.setup_db import build, temporary_database


@pytest.fixture(scope="session")
def template():
    with temporary_database() as name:
        with connect(True, name) as owner:
            build(owner)
        yield name


@pytest.fixture
def database(template, monkeypatch):
    with temporary_database(template) as name:
        monkeypatch.setenv("DB_NAME", name)
        yield name


@pytest.fixture
def conn(database):
    with connect(database=database, autocommit=True) as connection:
        yield connection


@pytest.fixture
def owner(database):
    with connect(True, database, autocommit=True) as connection:
        yield connection


@pytest.fixture
def create(conn):
    def make(kg="3", end=2, oid=None, version=None):
        items = [{"description": "Книги", "weight": kg}]
        return save_order(conn, oid, 1, 1, end, 1, "Позвонить", items, version)

    return make


@pytest.fixture
def web(database):
    with TestClient(app, headers={"origin": "http://testserver"}) as client:
        yield client


@pytest.fixture
def form():
    return {
        "pickup": {"district_id": 1, "address": "Тверская, 1"},
        "dropoff": {"district_id": 2, "address": "Лесная, 5"},
        "tariff_id": 1,
        "items": [
            {"description": "Книги", "weight": 1},
            {"description": "Пакет", "weight": 2},
        ],
    }
