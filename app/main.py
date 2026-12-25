import logging

import psycopg
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import catalog, orders, reports
from app.db import ROOT
from app.errors import errors
from app.pages import pages
from app.security import Db, check_origin
from app.validation import error_status, error_text

app = FastAPI(
    title="Маяк · Городская доставка",
    description="Локальное рабочее место диспетчера. Для изменения данных "
    "из терминала передавайте заголовок X-Requested-With: Mayak.",
)
app.mount("/static", StaticFiles(directory=ROOT / "app/static"), name="static")
for router in (orders.router, catalog.router, reports.router):
    app.include_router(
        router,
        prefix="/api",
        dependencies=[Depends(check_origin)],
        responses=errors(422, 500, 503),
    )


@app.exception_handler(RequestValidationError)
def invalid(request: Request, exc):
    error = exc.errors()[0]
    key = str(error["loc"][-1])
    message = {
        "version": "Укажите версию из актуальной карточки или списка",
        "q": "Поисковый запрос не должен превышать 100 символов",
        "phone": "Введите телефон в формате +79001234567",
        "weight": "Проверьте вес. Допустимо до трех знаков после запятой",
        "amount": "Проверьте сумму оплаты",
        "items": "Укажите от 1 до 50 посылок",
        "name": "Проверьте имя или название",
        "address": "Укажите улицу и дом",
    }.get(key, "Проверьте заполнение полей и формат данных")
    return JSONResponse({"detail": message, "field": key}, 422)


@app.exception_handler(ValueError)
@app.exception_handler(psycopg.Error)
def database_error(request: Request, exc):
    if isinstance(exc, psycopg.Error):
        logging.warning("SQLSTATE %s", exc.sqlstate)
    return JSONResponse({"detail": error_text(exc)}, error_status(exc))


@app.exception_handler(Exception)
def unexpected(request: Request, exc):
    return JSONResponse({"detail": "Внутренняя ошибка сервера"}, 500)


@app.get(
    "/health",
    responses=errors(500, 503),
    tags=["Система"],
    summary="Проверить подключение к базе",
)
def health(db: Db) -> dict:
    db.execute("SELECT 1 FROM orders LIMIT 1")
    return {"status": "ok"}


app.include_router(pages)
