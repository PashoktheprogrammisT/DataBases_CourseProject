import psycopg


def error_status(exc):
    if isinstance(exc, ValueError):
        return 422
    state = exc.sqlstate or ""
    if state == "P0002":
        return 404
    if state in ("23503", "23505", "40001", "40P01", "55P03"):
        return 409
    if state == "P0001":
        if exc.diag.message_primary in (
            "Превышен допустимый вес по тарифу",
            "Вес должен быть больше нуля",
        ):
            return 422
        return 409
    if state.startswith(("22", "23")):
        return 422
    if isinstance(exc, psycopg.OperationalError):
        return 503
    return 500


def error_text(exc):
    if isinstance(exc, ValueError):
        return str(exc)
    if isinstance(exc, psycopg.errors.RaiseException):
        return exc.diag.message_primary
    if error_status(exc) == 503:
        return "База данных временно недоступна. Повторите попытку позже"
    if exc.sqlstate == "22023" and exc.diag.message_primary in (
        "Укажите разные адреса отправления и получения",
        "Добавьте хотя бы одну посылку",
    ):
        return exc.diag.message_primary
    if exc.sqlstate == "23505":
        return {
            "clients_phone_key": (
                "Клиент с таким номером телефона уже существует"
            ),
            "couriers_phone_key": (
                "Курьер с таким номером телефона уже существует"
            ),
            "districts_name_key": "Район с таким названием уже существует",
            "tariffs_name_key": "Тариф с таким названием уже существует",
            "addresses_district_id_address_key": (
                "Такой адрес уже есть в этом районе"
            ),
        }.get(exc.diag.constraint_name, "Такая запись уже существует")
    return {
        "22P02": "Проверьте формат значения",
        "23503": (
            "Запись используется или связанный объект больше не существует"
        ),
        "23514": "Проверьте длину названия, суммы, адреса и ограничения веса",
        "23502": "Заполните все обязательные поля",
        "22001": "Слишком длинное значение",
        "22003": "Число превышает допустимый предел",
        "P0002": "Связанная запись не найдена",
        "40001": "Данные изменились. Повторите операцию",
        "40P01": "Конфликт транзакций. Повторите операцию",
    }.get(exc.sqlstate, "Операцию выполнить не удалось. Проверьте данные")
