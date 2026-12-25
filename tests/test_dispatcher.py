from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.db import SQL


def test_workspace(web):
    page = web.get("/", follow_redirects=False)
    assert page.status_code == 200 and "Диспетчер" in page.text
    assert "Справочники" in page.text and "Отчеты" in page.text
    assert not page.cookies
    paths = web.get("/openapi.json").json()["paths"]
    for path in paths:
        assert not path.startswith(("/api/auth", "/api/profile"))
        assert not path.endswith(("/accept", "/account"))


@pytest.mark.parametrize(
    "path",
    [
        "/register",
        "/login",
        "/staff/login",
        "/client",
        "/courier",
        "/api/auth/me",
    ],
)
def test_removed_routes(web, path):
    assert web.get(path).status_code == 404


def test_no_cross_site_changes(web):
    data = {"name": "Выставочный"}
    url = "/api/districts"
    assert (
        web.post(
            url, json=data, headers={"Origin": "http://example.org"}
        ).status_code
        == 403
    )
    del web.headers["origin"]
    assert web.post(url, json=data).status_code == 403
    assert (
        web.post(
            url, json=data, headers={"X-Requested-With": "Mayak"}
        ).status_code
        == 201
    )


def test_order_requires_customer(web, form):
    assert web.post("/api/orders", json=form).status_code == 422
    assert (
        web.post("/api/orders", json=dict(form, client_id=999999)).status_code
        == 409
    )
    assert web.get("/api/orders").json()["count"] == 1000


def test_intake_assignment_shift_cancel(web, form):
    client = {"name": "Алина Иванова", "phone": "+79991110188"}
    courier = {"name": "Олег Петров", "phone": "+79991110189", "active": False}
    customer = web.post("/api/clients", json=client).json()["id"]
    worker = web.post("/api/couriers", json=courier).json()["id"]
    order = web.post(
        "/api/orders", json=dict(form, client_id=customer)
    ).json()["id"]
    path = f"/api/orders/{order}"
    shift = f"/api/couriers/{worker}"
    assignment = {"courier_id": worker}
    assert web.post(path + "/assign", json=assignment).status_code == 409
    courier["version"] = web.get(shift).json()["version"]
    assert web.put(shift, json=dict(courier, active=True)).is_success
    assert web.post(path + "/assign", json=assignment).status_code == 204
    courier["version"] = web.get(shift).json()["version"]
    assert web.put(shift, json=courier).status_code == 409
    assert (
        web.delete(shift, params={"version": courier["version"]}).status_code
        == 409
    )
    assert web.get(path).json()["courier"] == courier["name"]
    assert web.post(path + "/cancel").status_code == 204
    assert web.put(shift, json=courier).is_success
    assert web.get(path).json()["status"] == "cancelled"


@pytest.mark.parametrize("other_order,other_worker", [(1000, 4), (997, 1)])
def test_simultaneous_assignments(web, conn, other_order, other_worker):
    barrier = Barrier(2)

    def send(pair):
        order, worker = pair
        barrier.wait(timeout=10)
        return web.post(
            f"/api/orders/{order}/assign", json={"courier_id": worker}
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(send, [(1000, 1), (other_order, other_worker)]))
    assert sorted(codes) == [204, 409]
    assert (
        conn.execute(
            (SQL / "check_integrity.sql").read_text(encoding="utf-8")
        ).fetchall()
        == []
    )


def test_stale_edit_rolls_back(web, owner, form):
    body = dict(form, client_id=1)
    oid = web.post("/api/orders", json=body).json()["id"]
    url = f"/api/orders/{oid}"
    body["version"] = web.get(url).json()["version"]
    assert (
        web.put(url, json=dict(body, comment="Позвонить")).status_code == 200
    )
    updated = web.get(url).json()
    assert updated["version"] == body["version"] + 1
    other = dict(
        body,
        pickup={"address": "Москва, Примерная, 77", "district_id": 1},
        items=[{"description": "Посылка", "weight": 5}],
    )
    reply = web.put(url, json=other)
    assert reply.status_code == 409 and "уже изменен" in reply.json()["detail"]
    assert web.get(url).json() == updated
    assert not owner.execute(
        "SELECT id FROM addresses WHERE address=%s",
        (other["pickup"]["address"],),
    ).fetchone()
    assert (
        owner.execute(
            "SELECT count(*) AS n FROM audit_log WHERE entity='orders' "
            "AND operation='UPDATE' AND (new_data->>'id')::int=%s",
            (oid,),
        ).fetchone()["n"]
        == 1
    )
    other.update(version=updated["version"], comment=updated["comment"])
    assert web.put(url, json=other).is_success
    saved = web.get(url).json()
    assert saved["comment"] == "Позвонить" and saved["cost"] == "350.00"


def test_concurrent_edits(web, form):
    body = dict(form, client_id=1)
    oid = web.post("/api/orders", json=body).json()["id"]
    url = f"/api/orders/{oid}"
    body["version"] = web.get(url).json()["version"]
    barrier = Barrier(2)

    def send(text):
        barrier.wait(timeout=10)
        return web.put(url, json=dict(body, comment=text)).status_code

    choices = ["Оставить на стойке", "Передать лично"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(send, choices))
    assert sorted(codes) == [200, 409]
    saved = web.get(url).json()
    assert saved["comment"] == choices[codes.index(200)]
    assert saved["version"] == body["version"] + 1


def test_edit_requires_integer_version(web, form):
    body = dict(form, client_id=1)
    oid = web.post("/api/orders", json=body).json()["id"]
    url = f"/api/orders/{oid}"
    for fields in ({}, {"version": True}, {"version": 0}):
        assert web.put(url, json=body | fields).status_code == 422
    assert web.get(url).json()["version"] == 1


def test_stale_delete_preserves_order_and_audit(web, owner, form):
    body = dict(form, client_id=1)
    oid = web.post("/api/orders", json=body).json()["id"]
    url = f"/api/orders/{oid}"
    version = web.get(url).json()["version"]
    body.update(version=version, comment="Передать лично")
    assert web.put(url, json=body).status_code == 200
    updated = web.get(url).json()
    query = "SELECT count(*) AS n FROM audit_log"
    before = owner.execute(query).fetchone()
    for params in ({}, {"version": 0}):
        assert web.delete(url, params=params).status_code == 422
    reply = web.delete(url, params={"version": version})
    assert reply.status_code == 409 and "уже изменен" in reply.json()["detail"]
    assert web.get(url).json() == updated
    assert owner.execute(query).fetchone() == before
    current = {"version": updated["version"]}
    assert web.delete(url, params=current).status_code == 204
    assert web.get(url).status_code == 404
    assert web.delete(url, params=current).status_code == 404


def test_concurrent_client_edits(web):
    url = "/api/clients/1"
    client = web.get(url).json()
    client.pop("id")
    barrier = Barrier(2)

    def send(name):
        barrier.wait(timeout=10)
        return web.put(url, json=dict(client, name=name)).status_code

    choices = ["Ольга", "Анна"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(send, choices))
    assert sorted(codes) == [200, 409]
    saved = web.get(url).json()
    assert saved["name"] == choices[codes.index(200)]
    assert saved["version"] == client["version"] + 1
