from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.db import QUERIES
from app.errors import errors
from app.queries import REPORTS, listing
from app.schemas import Page, ReportFilter
from app.security import Db

router = APIRouter(tags=["Обзор и отчеты"])


@router.get("/rates", summary="Тарифы доставки")
def rates(db: Db) -> list[dict]:
    return db.execute("SELECT * FROM tariffs ORDER BY id").fetchall()


@router.get("/options", summary="Списки для формы заказа")
def options(db: Db) -> dict:
    result = {
        "districts": db.execute(
            "SELECT * FROM districts ORDER BY name"
        ).fetchall(),
        "tariffs": rates(db),
    }
    result["clients"] = db.execute(
        "SELECT * FROM clients ORDER BY name"
    ).fetchall()
    result["couriers"] = db.execute(
        "SELECT id, name FROM v_available_couriers ORDER BY name"
    ).fetchall()
    return result


@router.get("/overview", summary="Сводка диспетчера")
def overview(db: Db) -> dict:
    stats = db.execute(
        """
        SELECT count(*) AS total,
            count(*) FILTER (WHERE status = 'new') AS waiting,
            count(*) FILTER (
                WHERE status IN ('assigned', 'transit')
            ) AS working,
            count(*) FILTER (WHERE status = 'delivered') AS done,
            count(*) FILTER (WHERE status = 'cancelled') AS cancelled
        FROM orders
        """,
    ).fetchone()
    result = {"stats": stats}
    stats["free"] = db.execute(
        "SELECT count(*) AS n FROM v_available_couriers"
    ).fetchone()["n"]
    result["chart"] = db.execute("""
        SELECT paid_at::date AS day, sum(amount) AS total FROM payments
        GROUP BY 1 ORDER BY 1 DESC LIMIT 7""").fetchall()[::-1]
    result["available"] = db.execute(
        "SELECT name FROM v_available_couriers ORDER BY name LIMIT 4"
    ).fetchall()
    return result


@router.get("/reports", summary="Доступные отчеты")
def reports() -> list[str]:
    return [r[0] for r in REPORTS]


@router.get(
    "/reports/{number}", responses=errors(404), summary="Построить отчет"
)
def report(
    number: int, filters: Annotated[ReportFilter, Query()], db: Db
) -> Page:
    if not 1 <= number <= len(REPORTS):
        raise HTTPException(404, "Нет такого отчета")
    query = QUERIES[number - 1]
    params = []
    if number == 3:
        if not filters.client_id:
            raise HTTPException(422, "Укажите клиента")
        params.append(filters.client_id)
    if filters.q:
        query = f"SELECT * FROM ({query}) r WHERE r::text ILIKE %s"
        params.append(f"%{filters.q.strip()}%")
    return listing(db, query, params, filters, *REPORTS[number - 1][1:])


@router.post(
    "/reports/refresh",
    status_code=204,
    responses=errors(403),
    summary="Обновить выручку",
)
def refresh(db: Db):
    db.execute("SELECT refresh_revenue()")
