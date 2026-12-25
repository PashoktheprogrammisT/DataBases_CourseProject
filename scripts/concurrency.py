from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic, sleep

import psycopg

from app.db import ROOT, connect, save_order
from scripts.setup_db import build, temporary_database

ASSIGN = "SELECT assign_courier(%s, %s)"


def prepare(name):
    with connect(database=name) as conn:
        courier = conn.execute(
            "INSERT INTO couriers (name, phone) "
            "VALUES ('Тест Конкуренции', '+79992225500') RETURNING id"
        ).fetchone()["id"]
        items = [{"description": "Посылка", "weight": 1}]
        orders = [
            save_order(conn, None, client, 1, 2, 1, "", items)
            for client in (1, 2)
        ]
    return courier, orders


def unsafe(name):
    with connect(True, name) as owner:
        owner.execute(
            "CREATE TABLE reservation AS "
            "SELECT id, NULL::integer AS courier_id FROM orders "
            "ORDER BY id LIMIT 2"
        )
        orders = owner.execute("SELECT id FROM reservation").fetchall()
    barrier = Barrier(2, timeout=10)

    def attempt(order):
        with connect(True, name) as conn:
            assert not conn.execute(
                "SELECT 1 FROM reservation WHERE courier_id = 1"
            ).fetchone()
            barrier.wait()
            conn.execute(
                "UPDATE reservation SET courier_id = 1 WHERE id = %s",
                (order["id"],),
            )

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(attempt, orders))
    with connect(True, name) as owner:
        result = owner.execute(
            "SELECT count(*) AS qty FROM reservation WHERE courier_id = 1"
        ).fetchone()
    assert result["qty"] == 2
    return "Без защиты оба подключения назначили одного курьера. Назначений 2"


def wait_for_lock(first, second_pid):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        blocked = first.execute(
            "SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s)) AS waiting",
            (second_pid,),
        ).fetchone()
        if blocked["waiting"]:
            return
        sleep(0.02)
    raise AssertionError("Ожидание блокировки не подтверждено")


def conflict(name, commit_first, reverse=False, one_order=False):
    courier, orders = prepare(name)
    if reverse:
        orders.reverse()
    a, b = orders
    other = courier
    expected = "Курьер уже выполняет другой заказ"
    if one_order:
        b = a
        expected = "Заказ уже обработан или удален"
        with connect(database=name) as conn:
            other = conn.execute(
                "INSERT INTO couriers (name, phone) "
                "VALUES ('Второй Курьер', '+79992225501') RETURNING id"
            ).fetchone()["id"]
        if reverse:
            courier, other = other, courier
    with connect(database=name) as first, connect(database=name) as second:
        first.execute(ASSIGN, (a, courier))
        second.execute("SET LOCAL lock_timeout = '15s'")
        pid = second.info.backend_pid
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(second.execute, ASSIGN, (b, other))
            try:
                wait_for_lock(first, pid)
            except Exception:
                first.rollback()
                raise
            if commit_first:
                first.commit()
            else:
                first.rollback()
            try:
                future.result(timeout=16)
            except psycopg.errors.RaiseException as exc:
                second.rollback()
                assert commit_first
                assert exc.diag.message_primary == expected
                outcome = f"{exc.sqlstate} - {exc.diag.message_primary}"
            else:
                second.commit()
                assert not commit_first
                outcome = f"принят заказ №{b}"
    winner = a if commit_first else b
    assigned = courier if commit_first else other
    with connect(True, name) as owner:
        rows = owner.execute(
            """
            SELECT o.id, o.courier_id, o.status,
                   (SELECT count(*) FROM order_status_history h
                    WHERE h.order_id = o.id) AS events,
                   (SELECT count(*) FROM audit_log l WHERE l.entity = 'orders'
                    AND (l.new_data->>'id')::int = o.id) AS audit
            FROM orders o WHERE o.id IN (%s, %s)
            """,
            tuple(orders),
        ).fetchall()
    assert len(rows) == 2
    for row in rows:
        won = row["id"] == winner
        assert row["courier_id"] == (assigned if won else None)
        assert row["status"] == ("assigned" if won else "new")
        assert row["events"] == row["audit"] == (2 if won else 1)
    action = "COMMIT" if commit_first else "ROLLBACK"
    target = (
        f"Заказ №{a}, курьеры №{courier} и №{other}"
        if one_order
        else f"Заказы №{a} и №{b}, курьер №{courier}"
    )
    return (
        f"{target}. Ожидание подтверждено. "
        f"Первое подключение выполнило {action}. Второе - {outcome}. "
        f"Заказ №{winner} у курьера №{assigned}. История и аудит проверены"
    )


def demo():
    with temporary_database() as template:
        with connect(True, template) as conn:
            build(conn)
        results = [unsafe(template)]
        for single in (True, False):
            for commit_first in (True, False):
                with temporary_database(template) as name:
                    results.append(
                        conflict(name, commit_first, one_order=single)
                    )
    text = "\n".join(results)
    print(text)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results/concurrency.txt").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    demo()
