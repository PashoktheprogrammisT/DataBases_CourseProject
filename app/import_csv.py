import csv
import sys
from pathlib import Path

import psycopg

from app.db import connect
from app.schemas import Person
from app.validation import error_text


def load_clients(conn, stream):
    reader = csv.DictReader(stream, delimiter=";", strict=True)
    if reader.fieldnames != ["name", "phone"]:
        raise ValueError("Ожидается заголовок name;phone")
    count, errors = 0, []
    with conn.transaction():
        for row in reader:
            try:
                if None in row or None in row.values():
                    raise ValueError("Ожидаются два поля")
                data = Person(**row).model_dump()
                with conn.transaction():
                    conn.execute(
                        "INSERT INTO clients (name, phone) "
                        "VALUES (%(name)s, %(phone)s)",
                        data,
                    )
                count += 1
            except (
                ValueError,
                psycopg.IntegrityError,
                psycopg.DataError,
            ) as exc:
                message = (
                    "Проверьте имя и телефон"
                    if isinstance(exc, ValueError)
                    else error_text(exc)
                )
                errors.append(f"Строка {reader.line_num} - {message}")
    return count, errors


if __name__ == "__main__":
    try:
        path = Path(sys.argv[1])
        with (
            connect() as db,
            path.open(encoding="utf-8-sig", newline="") as source,
        ):
            imported, rejected = load_clients(db, source)
        print(
            f"Добавлено {imported}, отклонено {len(rejected)}",
            *rejected,
            sep="\n",
        )
    except psycopg.Error as error:
        sys.exit(error_text(error))
    except (OSError, ValueError, csv.Error, IndexError):
        sys.exit("Импорт отменен. Проверьте путь, заголовок и кодировку CSV")
