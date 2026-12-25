from datetime import date

LIMIT = 12
HISTORY = """
    SELECT * FROM order_status_history
    WHERE order_id = %s ORDER BY changed_at, id
"""
REPORTS = [
    ("Реестр заказов", 1, "desc"),
    ("Свободные курьеры", 2, "asc"),
    ("История клиента", 2, "desc"),
    ("Постоянные клиенты", 3, "desc"),
    ("Популярность тарифов", 2, "desc"),
    ("Доставка дольше среднего", 3, "desc"),
    ("Рейтинг курьеров", 1, "asc"),
    ("Динамика выручки", 1, "desc"),
    ("Доставки по районам", 2, "desc"),
]


def paginated(query, params, sort, direction, page=1):
    tie = "".join(f", {i}" for i in (1, 2) if i != sort)
    statement = f"{query} ORDER BY {sort} {direction}{tie} LIMIT %s OFFSET %s"
    return statement, [*params, LIMIT, (page - 1) * LIMIT]


def order_query(filters):
    where = ["true"]
    params = []
    text = filters.get("q", "").strip()
    if text:
        where.append(
            "(id::text = %s OR client ILIKE %s OR phone ILIKE %s "
            "OR dropoff ILIKE %s OR courier ILIKE %s)"
        )
        params.extend([text.lstrip("#№")] + [f"%{text}%"] * 4)
    if filters.get("status") == "working":
        where.append("status IN ('assigned', 'transit')")
    elif filters.get("status") == "closed":
        where.append("status IN ('delivered', 'cancelled')")
    elif filters.get("status"):
        where.append("status = %s")
        params.append(filters["status"])
    if filters.get("district_id"):
        where.append("district_id = %s")
        params.append(filters["district_id"])
    try:
        if filters.get("since"):
            where.append("created_at >= %s::date")
            params.append(date.fromisoformat(filters["since"]))
        if filters.get("until"):
            where.append("created_at < %s::date + 1")
            params.append(date.fromisoformat(filters["until"]))
    except ValueError:
        raise ValueError("Проверьте даты периода") from None
    if (
        filters.get("since")
        and filters.get("until")
        and params[-2] > params[-1]
    ):
        raise ValueError(
            "Начало периода должно быть раньше окончания или совпадать с ним"
        )
    query = (
        "SELECT id, created_at, client, dropoff, courier, cost, status "
        "FROM v_order_details WHERE " + " AND ".join(where)
    )
    return query, params


def listing(db, query, params, filters, default=1, direction="desc"):
    columns = db.execute(
        f"SELECT * FROM ({query}) q LIMIT 0", params
    ).description
    headers = [column.name for column in columns if column.name != "version"]
    sort = filters.sort or default
    if sort > len(headers):
        raise ValueError("Нет такого столбца для сортировки")
    direction = filters.direction or direction
    count = db.execute(
        f"SELECT count(*) AS n FROM ({query}) q", params
    ).fetchone()["n"]
    pages = max(1, (count + LIMIT - 1) // LIMIT)
    page = min(filters.page, pages)
    data = db.execute(
        *paginated(query, params, sort, direction, page)
    ).fetchall()
    return dict(
        data=data,
        headers=headers,
        count=count,
        pages=pages,
        page=page,
        sort=sort,
        direction=direction,
    )
