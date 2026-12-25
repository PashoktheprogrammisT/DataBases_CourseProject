import secrets
from unittest.mock import Mock

import psycopg
import pytest

from app.db import connect
from scripts import setup_db


def test_setup_retries_only_connection(monkeypatch):
    ready = object()
    attempt = Mock(side_effect=[psycopg.OperationalError("starting"), ready])
    monkeypatch.setattr(setup_db, "connect", attempt)
    monkeypatch.setattr(setup_db.time, "sleep", Mock())
    assert setup_db.connect_for_setup() is ready
    assert attempt.call_count == 2


def test_setup_wrong_database_password(monkeypatch):
    password = secrets.token_hex(24)
    failure = psycopg.OperationalError(
        f"password authentication failed {password}"
    )
    attempt = Mock(side_effect=failure)
    monkeypatch.setattr(setup_db, "connect", attempt)
    with pytest.raises(RuntimeError, match="POSTGRES_PASSWORD") as error:
        setup_db.connect_for_setup()
    attempt.assert_called_once_with(admin=True)
    assert password not in str(error.value)


def test_first_run_without_accounts(monkeypatch):
    for key in ("DEMO_PASSWORD", "DISPATCHER_PASSWORD", "SESSION_SECRET"):
        monkeypatch.delenv(key, raising=False)
    with (
        setup_db.temporary_database() as name,
        connect(True, name, True) as db,
    ):
        setup_db.build(db)
        setup_db.build(db)
        assert (
            db.execute("SELECT to_regclass('users') AS t").fetchone()["t"]
            is None
        )
        assert (
            db.execute("SELECT count(*) AS n FROM orders").fetchone()["n"]
            == 1000
        )
