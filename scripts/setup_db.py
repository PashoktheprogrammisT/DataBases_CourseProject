import os
import time
import uuid
from contextlib import contextmanager

from psycopg import OperationalError, sql

from app.db import SQL, connect

MIGRATIONS = sorted((SQL / "migrations").glob("*.sql"))
REFERENCE_TIME = "2026-03-16 18:00:00+03"


def script(conn, filename):
    conn.execute((SQL / filename).read_text(encoding="utf-8"))


def seed(conn, size, seed_at):
    if size < 20:
        raise ValueError("Для демонстрации нужно хотя бы 20 заказов")
    conn.execute(
        """
        SELECT set_config('delivery.size', %s, true),
               set_config('delivery.seed_at',
                   coalesce(%s::text, now()::text), true)
        """,
        (str(size), seed_at),
    )
    script(conn, "data/seed.sql")


def register(conn, version, path):
    conn.execute(
        "INSERT INTO schema_version (version, filename) VALUES (%s, %s)",
        (version, path.name),
    )


def prepare_versions(conn):
    state = conn.execute(
        """
        SELECT to_regclass('public.schema_version') IS NOT NULL AS tracked,
               to_regclass('public.orders') IS NOT NULL AS occupied
        """
    ).fetchone()
    if state["tracked"]:
        return
    if state["occupied"]:
        raise RuntimeError("Неизвестная структура базы. Установка отменена")
    conn.execute(
        """
        CREATE TABLE schema_version (
            version integer PRIMARY KEY,
            filename text NOT NULL UNIQUE,
            applied_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )
        """
    )


def build(conn, size=1000, seed_at=REFERENCE_TIME):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(10656)")
        prepare_versions(conn)
        applied = conn.execute(
            "SELECT version, filename FROM schema_version ORDER BY version"
        ).fetchall()
        expected = [
            {"version": version, "filename": path.name}
            for version, path in enumerate(MIGRATIONS, 1)
        ]
        if applied != expected[: len(applied)]:
            raise RuntimeError(
                "История миграций не совпадает с файлами проекта"
            )
        for version, path in enumerate(MIGRATIONS, 1):
            if not path.name.startswith(f"{version:03d}_"):
                raise RuntimeError(
                    f"Нарушена нумерация миграций у {path.name}"
                )
            if version <= len(applied):
                continue
            conn.execute(path.read_text(encoding="utf-8"))
            if version == 1 and size:
                seed(conn, size, seed_at)
            register(conn, version, path)


@contextmanager
def temporary_database(template=None):
    name = "lab_" + uuid.uuid4().hex
    create = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
    if template:
        create += sql.SQL(" TEMPLATE {}").format(sql.Identifier(template))
    with connect(admin=True, autocommit=True) as owner:
        owner.execute(create)
        try:
            yield name
        finally:
            owner.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                    sql.Identifier(name)
                )
            )


def connect_for_setup():
    for attempt in range(1, 6):
        try:
            return connect(admin=True)
        except OperationalError as error:
            rejected = "password authentication failed" in str(error)
            if error.sqlstate == "28P01" or rejected:
                raise RuntimeError(
                    "PostgreSQL отклонил POSTGRES_PASSWORD. Проверьте пароль, "
                    "с которым создавался том базы. Изменение .env не меняет "
                    "пароль в существующей базе. Не удаляйте том."
                ) from None
            if attempt == 5:
                raise
            print(f"PostgreSQL пока недоступен. Попытка {attempt}/5")
            time.sleep(2)


def initialize():
    print(
        f"Маяк · Диспетчер. Подключение к PostgreSQL, "
        f"версия схемы {len(MIGRATIONS)}"
    )
    with connect_for_setup() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(10656)")
        role = conn.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = 'dispatcher'"
        ).fetchone()
        if not role:
            conn.execute("CREATE ROLE dispatcher LOGIN")
        conn.execute(
            sql.SQL("ALTER ROLE dispatcher PASSWORD {}").format(
                sql.Literal(os.environ["APP_PASSWORD"])
            )
        )
        build(conn, seed_at=None)
    print(f"База готова. Версия схемы {len(MIGRATIONS)}")


if __name__ == "__main__":
    try:
        initialize()
    except (RuntimeError, ValueError) as error:
        raise SystemExit(f"Остановка init. {error}") from None
