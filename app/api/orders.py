from typing import Annotated

from fastapi import APIRouter, Query

from app.db import save_order
from app.errors import errors
from app.queries import HISTORY, listing, order_query
from app.schemas import (
    Assignment,
    Details,
    Filters,
    Id,
    Order,
    OrderUpdate,
    Page,
    Payment,
    Record,
)
from app.security import Db, require

router = APIRouter(prefix="/orders", tags=["Заказы"])


@router.get("", summary="Реестр заказов")
def orders(filters: Annotated[Filters, Query()], db: Db) -> Page:
    query, params = order_query(filters.model_dump(mode="json"))
    return listing(db, query, params, filters)


@router.get(
    "/{oid}",
    responses=errors(404),
    summary="Карточка, посылки, история и оплата",
)
def details(oid: Id, db: Db) -> Details:
    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    order = require(
        db.execute(
            """
            SELECT o.*, r.version,
                   a.district_id AS pickup_district_id,
                   d.name AS pickup_area
            FROM v_order_details o
            JOIN orders r ON r.id = o.id
            JOIN addresses a ON a.id = o.pickup_id
            JOIN districts d ON d.id = a.district_id
            WHERE o.id = %s
            """,
            (oid,),
        ).fetchone()
    )
    order["items"] = db.execute(
        "SELECT description, weight FROM order_items "
        "WHERE order_id = %s ORDER BY id",
        (oid,),
    ).fetchall()
    order["history"] = db.execute(HISTORY, (oid,)).fetchall()
    order["payment"] = db.execute(
        "SELECT * FROM payments WHERE order_id = %s", (oid,)
    ).fetchone()
    return order


def address_id(db, place):
    args = (place.district_id, place.address)
    query = "SELECT id FROM addresses WHERE district_id = %s AND address = %s"
    row = db.execute(query, args).fetchone()
    if not row:
        row = db.execute(
            "INSERT INTO addresses (district_id, address) VALUES (%s, %s) "
            "ON CONFLICT DO NOTHING RETURNING id",
            args,
        ).fetchone()
    return require(row or db.execute(query, args).fetchone())["id"]


def store(db, body, oid=None):
    items = [item.model_dump(mode="json") for item in body.items]
    key = save_order(
        db,
        oid,
        body.client_id,
        address_id(db, body.pickup),
        address_id(db, body.dropoff),
        body.tariff_id,
        body.comment.strip(),
        items,
        version=body.version if oid is not None else None,
    )
    return {"id": key}


@router.post(
    "",
    responses=errors(403, 404, 409),
    status_code=201,
    summary="Оформить доставку",
)
def create(body: Order, db: Db) -> Record:
    return store(db, body)


@router.put(
    "/{oid}",
    summary="Обновить новый заказ",
    description="Передайте version из карточки заказа. "
    "При конфликте обновите ее.",
    responses=errors(403, 404, 409),
)
def edit(oid: Id, body: OrderUpdate, db: Db) -> Record:
    return store(db, body, oid)


@router.delete(
    "/{oid}",
    responses=errors(403, 404, 409),
    description="Передайте version из открытой карточки заказа.",
    status_code=204,
    summary="Удалить новый заказ",
)
def remove(oid: Id, version: Id, db: Db):
    db.execute("SELECT delete_order(%s, %s)", (oid, version))


@router.post(
    "/{oid}/assign",
    status_code=204,
    responses=errors(403, 409),
    summary="Назначить курьера",
)
def assign(oid: Id, body: Assignment, db: Db):
    db.execute("SELECT assign_courier(%s, %s)", (oid, body.courier_id))


@router.post(
    "/{oid}/cancel",
    status_code=204,
    responses=errors(403, 409),
    summary="Отменить заказ",
)
def cancel(oid: Id, db: Db):
    db.execute("SELECT change_status(%s, 'cancelled')", (oid,))


@router.post(
    "/{oid}/transit",
    status_code=204,
    responses=errors(403, 409),
    summary="Отправить в путь",
)
def transit(oid: Id, db: Db):
    db.execute("SELECT change_status(%s, 'transit')", (oid,))


@router.post(
    "/{oid}/complete",
    status_code=204,
    responses=errors(403, 409),
    summary="Принять оплату и завершить",
)
def complete(oid: Id, body: Payment, db: Db):
    db.execute(
        "SELECT complete_order(%s, %s, %s)", (oid, body.amount, body.method)
    )
