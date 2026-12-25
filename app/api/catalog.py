import csv
from io import StringIO
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, UploadFile
from pydantic import create_model

from app.errors import errors
from app.import_csv import load_clients
from app.queries import listing
from app.schemas import (
    Address,
    BodyId,
    Courier,
    District,
    Id,
    Imported,
    Page,
    Paging,
    Person,
    Record,
    Tariff,
)
from app.security import Db, require

router = APIRouter(tags=["Справочники"])
CATALOG = {
    "clients": ("Клиенты", Person),
    "couriers": ("Курьеры", Courier),
    "addresses": ("Адреса", Address),
    "tariffs": ("Тарифы", Tariff),
    "districts": ("Районы", District),
}


def checked_change(db, table, pk, row):
    if row is not None:
        return row
    require(
        db.execute(f"SELECT id FROM {table} WHERE id = %s", (pk,)).fetchone()
    )
    raise HTTPException(
        409, "Запись уже изменена. Обновите страницу и проверьте данные."
    )


def register_routes(table, title, model):
    update = create_model(
        model.__name__ + "Update", __base__=model, version=(BodyId, ...)
    )
    card = create_model(model.__name__ + "Card", __base__=update, id=(Id, ...))
    fields = list(model.model_fields)
    cols = ", ".join(fields)
    base = f"/{table}"
    item = base + "/{pk}"

    @router.get(base, summary=title + " • список")
    def index(filters: Annotated[Paging, Query()], db: Db) -> Page:
        query = f"SELECT id, {cols} FROM {table}"
        if table == "couriers":
            query = """
                SELECT t.id, t.name, t.phone, t.active,
                       CASE
                           WHEN NOT t.active THEN 'Вне смены'
                           WHEN EXISTS (
                               SELECT 1 FROM v_available_couriers
                               WHERE id = t.id
                           ) THEN 'Свободен'
                           ELSE 'Занят'
                       END AS availability
                FROM couriers t
            """
        if table == "addresses":
            query = """
                SELECT a.id, d.name AS district, a.address
                FROM addresses a
                JOIN districts d ON a.district_id = d.id
            """
        params = []
        if filters.q:
            query = f"SELECT * FROM ({query}) r WHERE r::text ILIKE %s"
            params.append(f"%{filters.q.strip()}%")
        query = (
            f"SELECT r.*, t.version FROM ({query}) r "
            f"JOIN {table} t ON t.id = r.id"
        )
        return listing(db, query, params, filters)

    @router.get(item, responses=errors(404), summary=title + " • карточка")
    def read(pk: Id, db: Db) -> card:
        return require(
            db.execute(
                f"SELECT * FROM {table} WHERE id = %s", (pk,)
            ).fetchone()
        )

    @router.post(
        base,
        responses=errors(403, 409),
        status_code=201,
        summary=title + " • добавить",
    )
    def create(body: model, db: Db) -> Record:
        marks = ", ".join(["%s"] * len(fields))
        row = db.execute(
            f"INSERT INTO {table} ({cols}) VALUES ({marks}) RETURNING id",
            [getattr(body, key) for key in fields],
        ).fetchone()
        return row

    @router.put(
        item,
        responses=errors(403, 404, 409),
        description="Верните version из карточки без изменений.",
        summary=title + " • изменить",
    )
    def change(pk: Id, body: update, db: Db) -> Record:
        sets = ", ".join(f"{key} = %s" for key in fields)
        row = db.execute(
            f"UPDATE {table} SET {sets} "
            f"WHERE id = %s AND version = %s RETURNING id",
            [getattr(body, key) for key in fields] + [pk, body.version],
        ).fetchone()
        return checked_change(db, table, pk, row)

    @router.delete(
        item,
        responses=errors(403, 404, 409),
        description="Передайте version из строки списка или карточки.",
        status_code=204,
        summary=title + " • удалить",
    )
    def remove(pk: Id, version: Id, db: Db):
        row = db.execute(
            f"DELETE FROM {table} WHERE id = %s AND version = %s RETURNING id",
            (pk, version),
        ).fetchone()
        checked_change(db, table, pk, row)


for name, (title, model) in CATALOG.items():
    register_routes(name, title, model)


@router.post(
    "/import", responses=errors(403, 413), summary="Загрузить клиентов из CSV"
)
def upload(file: UploadFile, db: Db) -> Imported:
    if file.size and file.size > 2_000_000:
        raise HTTPException(413, "Допустимый размер файла - 2 МБ")
    try:
        count, errors = load_clients(
            db, StringIO(file.file.read().decode("utf-8-sig"))
        )
    except (UnicodeError, csv.Error):
        raise HTTPException(
            422, "Проверьте кодировку UTF-8 и структуру CSV"
        ) from None
    return {"count": count, "errors": errors}
