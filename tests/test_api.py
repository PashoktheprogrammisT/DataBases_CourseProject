import psycopg
import pytest


@pytest.mark.parametrize(
    "table,data,field",
    [
        ("clients", {"name": "Иван", "phone": "+79998881234"}, "name"),
        (
            "couriers",
            {"name": "Олег", "phone": "+79998881235", "active": "on"},
            "name",
        ),
        ("districts", {"name": "Горный"}, "name"),
        ("addresses", {"district_id": 1, "address": "Мира, 11"}, "address"),
        (
            "tariffs",
            {"name": "Лето", "base": "200", "per_kg": "1", "max_kg": "3"},
            "name",
        ),
    ],
)
def test_directory_crud(web, table, data, field):
    url = f"/api/{table}"
    row = web.post(url, json=data)
    assert row.status_code == 201, row.text
    target = f"{url}/{row.json()['id']}"
    assert web.get(target).json()[field] == data[field]
    data["version"] = web.get(target).json()["version"]
    data[field] = "Тест Изменения"
    assert web.put(target, json=data).status_code == 200
    assert web.get(url, params={"q": "Изменения"}).json()["count"] == 1
    changed = web.get(target).json()
    assert changed["version"] == data["version"] + 1
    assert web.put(target, json=data).status_code == 409
    assert (
        web.delete(target, params={"version": data["version"]}).status_code
        == 409
    )
    assert web.get(target).json() == changed
    assert (
        web.delete(target, params={"version": changed["version"]}).status_code
        == 204
    )
    assert web.get(target).status_code == 404


def test_paging_and_filter(web):
    page = web.get("/api/orders?page=2&sort=1&direction=asc").json()
    assert page["pages"] == 84 and [r["id"] for r in page["data"]] == list(
        range(13, 25)
    )
    assert (
        web.get("/api/orders?since=2026-03-16&until=2026-03-15").status_code
        == 422
    )
    assert web.get("/api/orders?status=new").json()["count"] == 8
    assert web.get("/api/orders?status=working").json()["count"] == 12
    assert web.get("/api/orders?district_id=2").json()["count"] > 0
    assert web.get("/api/orders?q=Иван").json()["count"] > 0
    assert web.get("/api/orders/999999").status_code == 404


@pytest.mark.parametrize("n", range(1, 10))
def test_reports(web, n):
    for text in ("", "1"):
        page = web.get(f"/api/reports/{n}", params={"q": text, "client_id": 1})
        assert page.status_code == 200, page.text
        assert page.json()["headers"]


def test_pages_and_contract(web):
    for url in [
        "/",
        "/health",
        "/dispatcher",
        "/api/options",
        "/api/overview",
        "/api/rates",
    ]:
        assert web.get(url).status_code == 200, url
    for url in ("/docs", "/redoc"):
        response = web.get(url)
        assert response.status_code == 200, url
        assert "/openapi.json" in response.text
        assert "/static/vendor/" not in response.text
    paths = web.get("/openapi.json").json()["paths"]
    assert "/api/orders/{oid}/assign" in paths and "/api/import" in paths


@pytest.mark.parametrize(
    "error,code",
    [(psycopg.OperationalError, 503), (psycopg.ProgrammingError, 500)],
)
def test_errors(web, monkeypatch, error, code):
    def fail():
        raise error("INTERNAL_SQL")

    monkeypatch.setattr("app.security.connect", fail)
    result = web.get("/api/orders")
    assert result.status_code == code and "INTERNAL_SQL" not in result.text


def test_dispatcher_lifecycle(web, owner, form):
    body = dict(form, client_id=1)
    response = web.post("/api/orders", json=body)
    assert response.status_code == 201, response.text
    url = "/api/orders/" + str(response.json()["id"])
    body["version"] = web.get(url).json()["version"]
    assert web.put(url, json={**body, "comment": "Новый"}).status_code == 200
    assert web.post(url + "/assign", json={"courier_id": 1}).status_code == 204
    assert web.post(url + "/transit").status_code == 204
    assert (
        web.post(
            url + "/complete", json={"amount": 289, "method": "card"}
        ).status_code
        == 409
    )
    payment = {"amount": 290, "method": "cash"}
    assert web.post(url + "/complete", json=payment).status_code == 204
    assert web.post(url + "/complete", json=payment).status_code == 409
    assert web.get(url).json()["payment"]["amount"] == "290.00"
    assert web.post("/api/reports/refresh").status_code == 204
    assert web.delete("/api/orders/997?version=1").status_code == 204


def test_address_rollback(web, conn, form):
    body = dict(form, client_id=1, dropoff=form["pickup"])
    assert web.post("/api/orders", json=body).status_code == 422
    assert (
        conn.execute("SELECT count(*) AS n FROM addresses").fetchone()["n"]
        == 100
    )


@pytest.mark.parametrize("field", ["client_id", "tariff_id", "district_id"])
def test_strict_order_identifiers(web, form, field):
    body = dict(form, client_id=1)
    target = body["pickup"] if field == "district_id" else body
    for value in (True, False, 1.0, "1", 0, -1, 2147483648):
        target[field] = value
        result = web.post("/api/orders", json=body)
        assert result.status_code == 422 and result.json()["field"] == field
    assert web.get("/api/orders").json()["count"] == 1000


def test_strict_assignment(web):
    result = web.post("/api/orders/1000/assign", json={"courier_id": True})
    assert result.status_code == 422
    assert web.get("/api/orders/1000").json()["status"] == "new"


@pytest.mark.parametrize("table", ["districts", "tariffs"])
def test_catalog_name_length(web, table):
    data = {"name": "Я" * 80}
    if table == "tariffs":
        data.update(base=100, per_kg=10, max_kg=15)
    assert web.post(f"/api/{table}", json=data).status_code == 201
    data["name"] += "Я"
    assert web.post(f"/api/{table}", json=data).status_code == 422


def test_search_limit(web):
    assert web.get("/api/orders", params={"q": "Я" * 100}).status_code == 200
    result = web.get("/api/orders", params={"q": "Я" * 101})
    assert result.status_code == 422 and "100" in result.json()["detail"]


def test_error_contract(web):
    spec = web.get("/openapi.json").json()
    models = spec["components"]["schemas"]
    assert "HTTPValidationError" not in models
    for name in ("ErrorResponse", "InputError"):
        assert models[name]["properties"]["detail"]["type"] == "string"
        assert models[name]["required"] == ["detail"]
    assert "field" in models["InputError"]["properties"]
    paths = spec["paths"]
    for path, methods in paths.items():
        for method, operation in methods.items():
            responses = operation["responses"]
            if path.startswith("/api/"):
                assert "422" in responses
            if method == "delete":
                assert any(
                    p["name"] == "version"
                    and p["in"] == "query"
                    and p["required"]
                    for p in operation["parameters"]
                )
            for code, response in responses.items():
                if int(code) >= 400:
                    schema = response["content"]["application/json"]["schema"]
                    name = "InputError" if code == "422" else "ErrorResponse"
                    assert schema["$ref"] == f"#/components/schemas/{name}"
    assert "409" in paths["/api/orders/{oid}/complete"]["post"]["responses"]
    invalid = web.delete("/api/orders/1000")
    assert invalid.status_code == 422 and invalid.json()["field"] == "version"
    assert isinstance(invalid.json()["detail"], str)
    missing = web.get("/api/reports/3")
    assert missing.status_code == 422 and set(missing.json()) == {"detail"}
