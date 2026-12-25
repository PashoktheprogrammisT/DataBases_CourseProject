import csv
from io import BytesIO, StringIO

import pytest

from app.db import ROOT
from app.import_csv import load_clients


def test_mixed_csv(conn):
    source = StringIO(
        "name;phone\nКатерина Петрова;+79990000003\n"
        "Семен Кузнецов;12345\nИнна Маркова;+79990000003\n"
        ";+79990000004\nАрина Шведова;+79990000005\n"
    )
    count, errors = load_clients(conn, source)
    assert count == 2
    assert "Клиент с таким номером телефона уже существует" in errors[1]
    assert [msg.split()[1] for msg in errors] == ["3", "4", "5"]
    assert conn.execute(
        "SELECT 1 FROM clients WHERE phone = '+79990000005'"
    ).fetchone()


def test_wrong_columns(conn):
    with pytest.raises(ValueError):
        load_clients(conn, StringIO("phone;name\n"))
    count, errors = load_clients(
        conn, StringIO("name;phone\nАнна\nАнна;1;2\n")
    )
    assert count == 0 and len(errors) == 2


def test_file_rollback(conn):
    source = StringIO('name;phone\nАнна;+79991112233\n"Ошибка;+79991112234\n')
    with pytest.raises(csv.Error):
        load_clients(conn, source)
    assert not conn.execute(
        "SELECT 1 FROM clients WHERE phone = '+79991112233'"
    ).fetchone()


def test_utf8_bom_web(web):
    source = "name;phone\nАнна;+7 (999) 111-22-33\n".encode("utf-8-sig")
    result = web.post(
        "/api/import", files={"file": ("clients.csv", BytesIO(source))}
    )
    assert result.status_code == 200
    assert result.json() == {"count": 1, "errors": []}


def test_clients_csv(web, conn):
    content = (ROOT / "examples/clients.csv").read_bytes()
    assert content.startswith(b"\xef\xbb\xbf")
    result = web.post("/api/import", files={"file": ("clients.csv", content)})
    assert result.json() == {"count": 2, "errors": []}
    assert (
        conn.execute(
            "SELECT name FROM clients WHERE phone = '+79990000001'"
        ).fetchone()["name"]
        == "Виктория Миронова"
    )
