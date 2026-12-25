from pydantic import BaseModel


class ErrorResponse(BaseModel):
    detail: str


class InputError(ErrorResponse):
    field: str | None = None


MESSAGES = {
    403: "Запрос отправлен из недопустимого источника",
    404: "Запись или связанный объект не найдены",
    409: "Запись изменилась или операция нарушает бизнес-правило",
    413: "Размер файла превышает 2 МБ",
    422: "Некорректные данные запроса",
    500: "Внутренняя ошибка сервера",
    503: "База данных временно недоступна",
}


def errors(*codes):
    return {
        code: {
            "description": MESSAGES[code],
            "model": InputError if code == 422 else ErrorResponse,
        }
        for code in codes
    }
