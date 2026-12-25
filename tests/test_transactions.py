import psycopg
import pytest

from app.db import save_order

COMPLETE = "SELECT complete_order(%s, 290, 'card')"


def snapshot(owner):
    return owner.execute(
        """
        SELECT (SELECT count(*) FROM orders) AS orders,
               (SELECT count(*) FROM order_items) AS items,
               (SELECT count(*) FROM payments) AS payments,
               (SELECT count(*) FROM audit_log) AS audit,
               (SELECT count(*) FROM order_status_history) AS history,
               (SELECT count(*) FROM v_available_couriers) AS free
        """
    ).fetchone()


def in_transit(conn, create):
    oid = create()
    conn.execute("SELECT assign_courier(%s, 1)", (oid,))
    conn.execute("SELECT change_status(%s, 'transit')", (oid,))
    return oid


def test_atomic_creation(conn, owner):
    items = [
        {"description": "Книга", "weight": 2},
        {"description": "", "weight": 1},
    ]
    before = snapshot(owner)
    with pytest.raises(psycopg.errors.CheckViolation):
        save_order(conn, None, 1, 1, 2, 1, "", items)
    assert snapshot(owner) == before


def test_atomic_payment(conn, owner, create):
    oid = in_transit(conn, create)
    before = snapshot(owner)
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("SELECT complete_order(%s, 1, 'cash')", (oid,))
    assert snapshot(owner) == before
    with pytest.raises(psycopg.errors.DivisionByZero), conn.transaction():
        conn.execute(COMPLETE, (oid,))
        assert (
            conn.execute(
                "SELECT amount FROM payments WHERE order_id = %s", (oid,)
            ).fetchone()["amount"]
            == 290
        )
        conn.execute("SELECT 1 / 0")
    assert snapshot(owner) == before
    row = conn.execute(
        "SELECT status FROM orders WHERE id = %s", (oid,)
    ).fetchone()
    assert row["status"] == "transit"
    assert not conn.execute(
        "SELECT 1 FROM v_available_couriers WHERE id = 1"
    ).fetchone()


def test_lifecycle_and_audit(conn, owner, create):
    oid = in_transit(conn, create)
    conn.execute(COMPLETE, (oid,))
    history = conn.execute(
        "SELECT status FROM order_status_history "
        "WHERE order_id = %s ORDER BY id",
        (oid,),
    )
    assert [r["status"] for r in history] == [
        "new",
        "assigned",
        "transit",
        "delivered",
    ]
    assert conn.execute(
        "SELECT 1 FROM v_available_couriers WHERE id = 1"
    ).fetchone()
    entries = owner.execute(
        """
        SELECT * FROM audit_log WHERE
            (entity = 'orders' AND (new_data->>'id')::int = %s)
            OR (entity = 'payments' AND (new_data->>'order_id')::int = %s)
        ORDER BY id
        """,
        (oid, oid),
    ).fetchall()
    assert len(entries) == 5
    assert entries[-2]["entity"] == "payments"
    assert entries[-2]["operation"] == "INSERT"
    assert entries[-1]["old_data"]["status"] == "transit"
    assert entries[-1]["new_data"]["status"] == "delivered"
    assert all(r["actor"] == "dispatcher" for r in entries)


def test_duplicate_payment(conn, owner, create):
    oid = in_transit(conn, create)
    conn.execute(COMPLETE, (oid,))
    before = snapshot(owner)
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute(COMPLETE, (oid,))
    assert snapshot(owner) == before
    for table, condition in (
        ("payments", "amount = 290"),
        ("order_status_history", "status = 'delivered'"),
    ):
        rows = owner.execute(
            f"SELECT 1 FROM {table} WHERE order_id = %s AND {condition}",
            (oid,),
        ).fetchall()
        assert len(rows) == 1
