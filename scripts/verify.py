import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from urllib.request import urlopen

from app.db import ROOT, SQL, connect
from scripts.benchmark import benchmark, source_id
from scripts.concurrency import demo

RESULTS = ROOT / "results"


def inspect_site():
    base = os.getenv("WEB_URL", "http://web:5000").rstrip("/")
    pages = [
        "/health",
        "/dispatcher",
        "/",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/api/rates",
        "/static/bootstrap.min.css",
        "/static/style.css",
    ]
    pages.extend(
        f"/static/js/{module}.js"
        for module in ("common", "list", "orders", "catalog", "cabinet")
    )
    for path in pages:
        with urlopen(base + path, timeout=15) as page:
            if page.status != 200 or not page.read():
                raise RuntimeError(f"Недоступна страница {path}")
    with connect() as db:
        issues = db.execute(
            (SQL / "check_integrity.sql").read_text(encoding="utf-8")
        ).fetchall()
        if issues:
            raise RuntimeError(
                f"Нарушена целостность данных. Найдено {len(issues)}"
            )
        stats = db.execute(
            "SELECT count(*) AS qty, current_user AS role FROM orders"
        ).fetchone()
    return (
        f"HTTP проверок - {len(pages)}. Роль - {stats['role']}. "
        f"Заказов в рабочей БД - {stats['qty']}. Нарушений целостности - 0."
    )


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def verify():
    RESULTS.mkdir(exist_ok=True)
    summary = RESULTS / "verification.txt"
    summary.write_text(
        "Проверка начата. Завершение не подтверждено.\n", encoding="utf-8"
    )
    run("ruff", "check", "app", "scripts", "tests")
    run("ruff", "format", "--check", "app", "scripts", "tests")
    checks = inspect_site()
    print(checks)
    report = RESULTS / "tests.xml"
    run(sys.executable, "-m", "pytest", "-v", "--junitxml", str(report))
    suite = ET.parse(report).getroot().find("testsuite")
    total = int(suite.get("tests"))
    if not total or any(
        int(suite.get(key)) for key in ("skipped", "errors", "failures")
    ):
        raise RuntimeError("Не все тесты выполнены успешно")
    demo()
    benchmark(100000)
    text = (
        f"SHA-256 исходных файлов - {source_id()}\n"
        "Проверки Ruff и форматирования пройдены.\n"
        f"{checks}\n"
        f"Тестов пройдено - {total}. Ошибок и пропусков - 0.\n"
        "Конкурентные операции проверены. "
        "Измерения на 100 000 заказов завершены.\n"
    )
    summary.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    verify()
