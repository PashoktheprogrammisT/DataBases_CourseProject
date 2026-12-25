from datetime import date

import pytest

from app.db import QUERIES, connect, save_order
from scripts.setup_db import build, temporary_database


@pytest.fixture(scope="module")
def sample():
    with temporary_database() as name:
        with connect(True, name) as owner:
            build(owner, size=0)
            owner.execute(
                """
                INSERT INTO clients (name, phone)
                VALUES ('Клиент', '+70000000001');
                INSERT INTO couriers (name, phone) VALUES
                    ('Анна', '+70000000002'), ('Борис', '+70000000003');
                INSERT INTO districts (name) VALUES ('Центр'), ('Юг');
                INSERT INTO addresses (district_id, address)
                VALUES (1, 'Мира, 2'), (2, 'Мира, 5');
                INSERT INTO tariffs (name, base, per_kg, max_kg)
                VALUES ('Обычный', 200, 30, 10), ('Резерв', 150, 10, 10)
                """
            )
        with connect(database=name) as conn:
            for i in range(1, 7):
                weights = [1, 2] if i == 3 else [i]
                items = [
                    {"description": "Книга", "weight": w} for w in weights
                ]
                oid = save_order(conn, None, 1, 1, 2, 1, "", items)
                conn.execute(
                    "SELECT assign_courier(%s, %s)", (oid, 1 if i % 2 else 2)
                )
                conn.execute("SELECT change_status(%s, 'transit')", (oid,))
                conn.execute(
                    "SELECT complete_order(%s, %s, 'cash')",
                    (oid, 200 + 30 * i),
                )
        with connect(True, name) as owner:
            owner.execute(
                """
                UPDATE payments
                SET paid_at = timestamp '2026-01-01 10:00'
                    + CASE WHEN order_id <= 3 THEN 0 ELSE 2 END
                    * interval '1 day';
                UPDATE orders o
                SET created_at = p.paid_at
                    - (ARRAY[1,2,3,3,5,4])[o.id] * interval '1 minute'
                FROM payments p WHERE o.id = p.order_id;
                UPDATE order_status_history h
                SET changed_at = CASE h.status
                    WHEN 'new' THEN o.created_at
                    WHEN 'assigned' THEN o.created_at + interval '10 seconds'
                    WHEN 'transit' THEN o.created_at + interval '20 seconds'
                    ELSE p.paid_at END
                FROM orders o JOIN payments p ON p.order_id = o.id
                WHERE h.order_id = o.id
                """
            )
        yield name


@pytest.fixture
def report(sample):
    with connect(database=sample) as conn:

        def run(n):
            return conn.execute(
                QUERIES[n - 1], (1,) if n == 3 else ()
            ).fetchall()

        try:
            yield run
        finally:
            conn.rollback()


def test_order_register_and_parcels(report):
    assert len(report(1)) == len(report(3)) == 6
    assert len(report(2)) == 2
    orders = {r["Заказ"]: r for r in report(3)}
    assert orders[3]["Вес, кг"] == 3 and orders[3]["Сумма, ₽"] == 290


def test_regular_customer(report):
    assert report(4)[0]["Заказов"] == 6
    assert report(4)[0]["Сумма, ₽"] == 1830


def test_unused_tariff(report):
    tariffs = {r["Тариф"]: r for r in report(5)}
    assert tariffs["Обычный"]["Средний чек, ₽"] == 305
    assert tariffs["Обычный"]["Выручка, ₽"] == 1830
    assert tariffs["Резерв"]["Заказов"] == 0


def test_slow_trips_and_equal_rank(report):
    assert {r["Заказ"] for r in report(6)} == {5, 6}
    ranks = {r["Курьер"]: r for r in report(7)}
    assert set(ranks) == {"Анна", "Борис"}
    for row in ranks.values():
        assert row["Доставок"] == row["Среднее, мин"] == 3
        assert row["Место"] == 1
    assert ranks["Анна"]["Выручка, ₽"] == 870
    assert ranks["Борис"]["Выручка, ₽"] == 960


def test_refresh_and_empty_day(sample):
    with connect(database=sample) as conn:
        assert not conn.execute(QUERIES[7]).fetchall()
        conn.execute("SELECT refresh_revenue()")
        days = sorted(
            conn.execute(QUERIES[7]).fetchall(), key=lambda row: row["Дата"]
        )
        expected = [
            (3, 780, None, 780),
            (0, 0, -780, 780),
            (3, 1050, 1050, 1830),
        ]
        assert len(days) == 3
        for day, (qty, revenue, diff, total) in enumerate(expected, 1):
            assert days[day - 1] == {
                "Дата": date(2026, 1, day),
                "Доставок": qty,
                "Выручка, ₽": revenue,
                "За сутки, ± ₽": diff,
                "Накоплено, ₽": total,
            }
        conn.rollback()


def test_revenue_by_area(report):
    areas = {r["Район"]: r for r in report(9)}
    assert areas["Центр"]["Доставок"] == areas["Центр"]["Выручка, ₽"] == 0
    assert areas["Юг"]["Доставок"] == 6
    assert areas["Юг"]["Выручка, ₽"] == 1830
