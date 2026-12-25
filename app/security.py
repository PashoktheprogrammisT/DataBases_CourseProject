from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from psycopg import Connection

from app.db import connect


def check_origin(request: Request):
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    origin = request.headers.get("origin")
    if origin:
        source = urlsplit(origin)
        if (
            source.scheme == request.url.scheme
            and source.netloc == request.url.netloc
        ):
            return
    elif request.headers.get("X-Requested-With") == "Mayak":
        return
    raise HTTPException(403, "Откройте форму на сайте службы доставки")


def database():
    with connect() as db:
        yield db


Db = Annotated[Connection, Depends(database, scope="function")]


def require(row):
    if row is None:
        raise HTTPException(404, "Запись не найдена")
    return row
