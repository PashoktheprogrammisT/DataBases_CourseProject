import psycopg
import pytest

from app.db import SQL, connect
from scripts.setup_db import (
    MIGRATIONS,
    build,
    temporary_database,
)

CHECK = (SQL / "check_integrity.sql").read_text(encoding="utf-8")


def test_initial_data(conn):
    result = conn.execute(
        "SELECT count(*) AS n, count(DISTINCT status) AS states FROM orders"
    ).fetchone()
    assert result == {"n": 1000, "states": 5}
    assert conn.execute(CHECK).fetchall() == []


def test_integrity_detects_missing_payment(owner):
    row = owner.execute(
        "DELETE FROM payments WHERE order_id = "
        "(SELECT min(order_id) FROM payments) "
        "RETURNING order_id"
    ).fetchone()
    assert owner.execute(CHECK).fetchall() == [
        {"problem": "Оплата", "object_id": row["order_id"]}
    ]


def test_privileges(conn):
    assert (
        conn.execute("SELECT current_user AS role").fetchone()["role"]
        == "dispatcher"
    )
    for statement in (
        "DELETE FROM payments",
        "SELECT persist_order(1,1,1,2,1,NULL,NULL)",
        "UPDATE orders SET cost = 1",
        "DELETE FROM audit_log",
        "DELETE FROM order_items",
        "SELECT * FROM schema_version",
        "DROP TABLE clients",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)


def test_comment_migration(monkeypatch):
    with temporary_database() as name, connect(True, name) as owner:
        with monkeypatch.context() as patch:
            patch.setattr("scripts.setup_db.MIGRATIONS", MIGRATIONS[:1])
            build(owner)
        query = "SELECT * FROM orders ORDER BY id"
        before = owner.execute(query).fetchall()
        paid = owner.execute(
            "SELECT * FROM payments ORDER BY order_id"
        ).fetchall()
        build(owner)
        after = owner.execute(query).fetchall()
        assert len(before) == 1000
        assert after == [dict(row, comment="", version=1) for row in before]
        assert (
            owner.execute(
                "SELECT * FROM payments ORDER BY order_id"
            ).fetchall()
            == paid
        )
        assert owner.execute(CHECK).fetchall() == []
        with pytest.raises(psycopg.errors.RaiseException), owner.transaction():
            owner.execute(
                "UPDATE addresses SET address = 'Изменено' WHERE id = 1"
            )


def test_repeat_setup_preserves_user_data(conn, owner):
    conn.execute(
        "INSERT INTO clients (name, phone) VALUES ('Тест', '+79994444111')"
    )
    query = "SELECT * FROM schema_version ORDER BY version"
    versions = owner.execute(query).fetchall()
    assert len(versions) == len(MIGRATIONS)
    build(owner, seed_at=None)
    assert owner.execute(query).fetchall() == versions
    assert conn.execute("SELECT 1 FROM clients WHERE name = 'Тест'").fetchone()
    assert (
        conn.execute("SELECT count(*) AS n FROM orders").fetchone()["n"]
        == 1000
    )


def test_fresh_demo_time():
    with temporary_database() as name, connect(True, name) as owner:
        owner.execute("SELECT now()")
        build(owner, seed_at=None)
        result = owner.execute(
            "SELECT max(created_at) = now() AS recent FROM orders"
        ).fetchone()
        assert result["recent"]


def test_unknown_schema_is_not_adopted():
    with temporary_database() as name, connect(True, name) as owner:
        owner.execute("CREATE TABLE orders (id integer)")
        with pytest.raises(RuntimeError, match="Неизвестная"):
            build(owner)
        assert not owner.execute(
            "SELECT to_regclass('schema_version') AS v"
        ).fetchone()["v"]


def test_broken_version_sequence(owner):
    owner.execute("DELETE FROM schema_version WHERE version = 3")
    with pytest.raises(RuntimeError, match="История"):
        build(owner)


def test_failed_upgrade_is_atomic(owner, tmp_path, monkeypatch):
    version = len(MIGRATIONS) + 1
    change = tmp_path / f"{version:03d}_change.sql"
    failure = tmp_path / f"{version + 1:03d}_failure.sql"
    change.write_text(
        "ALTER TABLE orders ADD COLUMN marker integer", encoding="utf-8"
    )
    failure.write_text("SELECT 1 / 0", encoding="utf-8")
    monkeypatch.setattr(
        "scripts.setup_db.MIGRATIONS", [*MIGRATIONS, change, failure]
    )
    with pytest.raises(psycopg.errors.DivisionByZero):
        build(owner)
    assert not owner.execute(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name = 'orders' AND column_name = 'marker'"
    ).fetchone()
    assert not owner.execute(
        "SELECT 1 FROM schema_version WHERE version = %s", (version,)
    ).fetchone()


@pytest.mark.parametrize("stage", [2, 3])
def test_migrations_preserve_data(monkeypatch, stage):
    with temporary_database() as name, connect(True, name) as owner:
        with monkeypatch.context() as patch:
            patch.setattr("scripts.setup_db.MIGRATIONS", MIGRATIONS[:stage])
            build(owner)
        owner.execute("UPDATE orders SET comment='Проверка' WHERE id=1000")
        tables = (
            "clients",
            "couriers",
            "addresses",
            "districts",
            "tariffs",
            "orders",
            "payments",
            "order_items",
            "order_status_history",
            "audit_log",
        )

        def rows(table):
            return owner.execute(
                f"SELECT * FROM {table} ORDER BY 1"
            ).fetchall()

        before = {table: rows(table) for table in tables}
        assert before["audit_log"]
        build(owner)
        build(owner)
        for table, records in before.items():
            if stage == 2 and table in tables[:6]:
                records = [dict(row, version=1) for row in records]
            assert rows(table) == records
        assert owner.execute(CHECK).fetchall() == []


@pytest.mark.parametrize(
    "table, field", [("orders", "comment"), ("clients", "name")]
)
def test_version_counter(owner, table, field):
    row = owner.execute(
        f"UPDATE {table} SET {field} = %s WHERE id = 1 RETURNING version",
        ("Проверка",),
    ).fetchone()
    assert row["version"] == 2
