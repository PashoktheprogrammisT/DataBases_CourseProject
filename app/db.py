import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "sql"
QUERIES = [
    path.read_text(encoding="utf-8").strip()
    for path in sorted((SQL / "reports").glob("*.sql"))
]


def connect(admin=False, database=None, autocommit=False):
    return psycopg.connect(
        host=os.getenv("DB_HOST", "db"),
        dbname=database or os.getenv("DB_NAME", "delivery"),
        user="postgres" if admin else "dispatcher",
        password=os.environ["POSTGRES_PASSWORD" if admin else "APP_PASSWORD"],
        connect_timeout=5,
        options="-c timezone=Europe/Moscow",
        row_factory=dict_row,
        autocommit=autocommit,
    )


def save_order(
    conn,
    order_id,
    client,
    pickup,
    dropoff,
    tariff,
    comment,
    items,
    version=None,
):
    row = conn.execute(
        "SELECT save_order(%s, %s, %s, %s, %s, %s, %s, %s) AS id",
        (
            order_id,
            client,
            pickup,
            dropoff,
            tariff,
            comment,
            Jsonb(items),
            version,
        ),
    ).fetchone()
    return row["id"]
