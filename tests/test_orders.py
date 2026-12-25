import psycopg
import pytest

from app.db import QUERIES, save_order


@pytest.mark.parametrize(
    "weight,end", [("11", 2), ("0", 2), ("-1", 2), ("1", 1)]
)
def test_bad_order(create, weight, end):
    with pytest.raises(
        (psycopg.errors.RaiseException, psycopg.errors.InvalidParameterValue)
    ):
        create(weight, end)


def test_weight_boundary_and_failed_edit(conn, create):
    oid = create("10")
    items = [
        {"description": "А", "weight": 6},
        {"description": "Б", "weight": 5},
    ]
    with pytest.raises(psycopg.errors.RaiseException, match="вес"):
        save_order(conn, oid, 1, 1, 2, 1, "", items, version=1)
    record = conn.execute(
        "SELECT cost, weight, description FROM orders o "
        "JOIN order_items i ON i.order_id = o.id WHERE o.id = %s",
        (oid,),
    ).fetchall()
    assert record == [{"cost": 500, "weight": 10, "description": "Книги"}]


def test_transitions_and_cancel(conn, create):
    oid = create()
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("SELECT change_status(%s, 'transit')", (oid,))
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("SELECT assign_courier(%s, 20)", (oid,))
    conn.execute("SELECT assign_courier(%s, 1)", (oid,))
    conn.execute("SELECT change_status(%s, 'cancelled')", (oid,))
    assert conn.execute(
        "SELECT 1 FROM v_available_couriers WHERE id = 1"
    ).fetchone()
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("SELECT delete_order(%s, 3)", (oid,))


def test_edit_delete(conn, create):
    oid = create()
    items = [{"description": "Чай", "weight": 4}]
    save_order(conn, oid, 2, 1, 5, 1, "Изменено", items, version=1)
    row = conn.execute(
        "SELECT cost, client_id, comment FROM v_order_details WHERE id = %s",
        (oid,),
    ).fetchone()
    assert row == {"cost": 320, "client_id": 2, "comment": "Изменено"}
    conn.execute("SELECT delete_order(%s, 2)", (oid,))
    for table, field in (
        ("orders", "id"),
        ("order_items", "order_id"),
        ("order_status_history", "order_id"),
    ):
        assert not conn.execute(
            f"SELECT 1 FROM {table} WHERE {field} = %s", (oid,)
        ).fetchone()


def test_comment_does_not_change_price(conn, create):
    oid = create()
    query = "SELECT cost FROM orders WHERE id = %s"
    conn.execute("UPDATE tariffs SET base = 255 WHERE id = 1")
    items = [{"description": "Книги", "weight": "3.000"}]
    save_order(conn, oid, 1, 1, 2, 1, "Изменен комментарий", items, version=1)
    assert conn.execute(query, (oid,)).fetchone()["cost"] == 290
    create("4", oid=oid, version=2)
    assert conn.execute(query, (oid,)).fetchone()["cost"] == 375


def test_address_history(conn):
    before = conn.execute(QUERIES[8]).fetchall()
    for statement in (
        "UPDATE addresses SET address = 'Мира, 22' WHERE id = 2",
        "UPDATE addresses SET district_id = 2 WHERE id = 2",
        "UPDATE districts SET name = 'Другой' WHERE id = 1",
    ):
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute(statement)
    assert conn.execute(QUERIES[8]).fetchall() == before
    conn.execute(
        "INSERT INTO addresses (district_id, address) VALUES (1, 'Новый дом')"
    )
    result = conn.execute(
        "UPDATE addresses SET district_id = 2 WHERE address = 'Новый дом'"
    )
    assert result.rowcount == 1


def test_changed_weight_limit(conn, create):
    oid = create("5")
    conn.execute("UPDATE tariffs SET max_kg = 1, base = 900 WHERE id = 1")
    items = [{"description": "Книги", "weight": 5}]
    save_order(conn, oid, 2, 1, 5, 1, "Позже", items, version=1)
    with pytest.raises(psycopg.errors.RaiseException, match="вес"):
        create("5")
    with pytest.raises(psycopg.errors.RaiseException, match="вес"):
        create("4", oid=oid, version=2)
    conn.execute("UPDATE tariffs SET max_kg=2 WHERE id=2")
    with pytest.raises(psycopg.errors.RaiseException, match="вес"):
        save_order(conn, oid, 2, 1, 5, 2, "", items, version=2)
    conn.execute("SELECT assign_courier(%s,1)", (oid,))
    row = conn.execute(
        "SELECT cost, status, comment, version FROM orders WHERE id=%s", (oid,)
    ).fetchone()
    assert row == dict(cost=350, status="assigned", comment="Позже", version=3)
