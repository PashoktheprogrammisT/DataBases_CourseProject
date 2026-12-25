import csv
import hashlib
import json
import platform
import sys
from datetime import datetime, timezone

from app.db import QUERIES, ROOT, connect
from app.queries import HISTORY, REPORTS, order_query, paginated
from scripts.setup_db import (
    MIGRATIONS,
    REFERENCE_TIME,
    build,
    script,
    temporary_database,
)

TITLES = {
    "client": "История клиента",
    "status": "Заказы за день",
    "archive": "Заказы за день годом ранее",
    "history": "История статусов",
    "write": "Добавление 1 000 событий",
}
INDEXES = ("orders_of_client", "orders_by_status", "history_of_order")
WRITE = """
    INSERT INTO order_status_history (order_id, status)
    SELECT i, 'new' FROM generate_series(1, 1000) i
"""


def workload():
    filters = {
        "status": "delivered",
        "since": "2026-03-15",
        "until": "2026-03-15",
    }
    archive = {**filters, "since": "2025-03-15", "until": "2025-03-15"}
    _, sort, direction = REPORTS[2]
    return {
        "client": paginated(QUERIES[2], [42], sort, direction),
        "status": paginated(*order_query(filters), 1, "desc"),
        "archive": paginated(*order_query(archive), 1, "desc"),
        "history": (HISTORY, (710,)),
        "write": (WRITE, ()),
    }


def source_id():
    digest = hashlib.sha256()
    for folder in ("app", "scripts", "tests", "sql"):
        for path in sorted((ROOT / folder).rglob("*")):
            if "vendor" in path.relative_to(ROOT).parts:
                continue
            if path.suffix in {".py", ".sql", ".html", ".js"} or path.name in {
                "style.css",
                "public.css",
            }:
                digest.update(path.relative_to(ROOT).as_posix().encode())
                digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def nodes(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from nodes(child)


def measure(conn, query, params, path):
    plans = []
    for trial in range(6):
        with conn.transaction(force_rollback=True):
            result = conn.execute(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + query, params
            )
            info = result.fetchone()["QUERY PLAN"][0]
            if trial:
                plans.append(info)
    path.write_text(
        json.dumps(plans, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    median = sorted(plans, key=lambda x: x["Execution Time"])[2]
    plan = median["Plan"]
    steps = list(nodes(plan))
    scans = [s for s in steps if "Scan" in s["Node Type"]]
    main = max(
        scans or steps,
        key=lambda x: x["Actual Total Time"] * x["Actual Loops"],
    )
    return {
        "ms": median["Execution Time"],
        "plan": " → ".join(s["Node Type"] for s in steps),
        "hits": plan["Shared Hit Blocks"],
        "read": plan["Shared Read Blocks"],
        "scan": main.get(
            "Index Name", main.get("Relation Name", main["Node Type"])
        ),
        "removed": main.get("Rows Removed by Filter", 0),
        "indexes": sorted(
            {s["Index Name"] for s in steps if "Index Name" in s}
        ),
    }


def compare(name, size, folder):
    rows = {}
    results = {}
    with (
        connect(True, name, True) as owner,
        connect(database=name, autocommit=True) as db,
    ):
        info = owner.execute(
            """
            SELECT version() AS version,
            (SELECT count(*) FROM orders) AS orders,
                   (SELECT count(*) FROM order_status_history) AS events,
                   current_setting('shared_buffers') AS buffers
            """
        ).fetchone()
        if info["orders"] != size:
            raise RuntimeError("Неверное количество заказов")
        owner.execute("DROP INDEX " + ", ".join(INDEXES))
        owner.execute("VACUUM ANALYZE")
        for stage in ("before", "after"):
            if stage == "after":
                script(owner, "migrations/004_indexes.sql")
            results[stage] = {}
            for key, (query, params) in workload().items():
                if key != "write":
                    current = db.execute(query, params).fetchall()
                    if not current or current != rows.setdefault(key, current):
                        raise RuntimeError(
                            f"Ошибка сравнения результатов {key}"
                        )
                path = folder / f"{key}_{stage}.json"
                connection = owner if key == "write" else db
                results[stage][key] = measure(connection, query, params, path)
        info["bytes"] = owner.execute(
            "SELECT sum(pg_relation_size(indexname::regclass)) AS total "
            "FROM pg_indexes WHERE schemaname = 'public' "
            "AND indexname = ANY(%s)",
            (list(INDEXES),),
        ).fetchone()["total"]
        for key, expected in rows.items():
            if db.execute(*workload()[key]).fetchall() != expected:
                raise RuntimeError("Вставки изменили контрольные данные")
        final = owner.execute(
            "SELECT count(*) AS n FROM order_status_history"
        ).fetchone()
        if final["n"] != info["events"]:
            raise RuntimeError("Пробная запись не откатилась")
    return info, results, {key: len(data) for key, data in rows.items()}


def report(folder, info, results, counts):
    finished = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lines = [
        "# Сравнение планов PostgreSQL",
        "",
        f"Время завершения в UTC - {finished}.",
        f"Python {platform.python_version()}, {info['version']}.",
        f"Версия схемы {len(MIGRATIONS)}. "
        f"SHA-256 исходных файлов `{source_id()}`.",
        "",
        f"Заказов {info['orders']}, событий {info['events']}.",
        f"Опорная дата {REFERENCE_TIME}.",
        f"Shared buffers - {info['buffers']}. "
        f"Размер индексов - {info['bytes']} байт.",
        "После прогрева взята медиана пяти запусков.",
        "Попадания и чтения относятся к корню плана с медианным временем.",
        "",
        "| Операция | До, мс | После, мс | Попадания до/после | Чтения | Δ |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    details = []
    with (folder / "comparison.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(
            [
                "Операция",
                "До, мс",
                "После, мс",
                "Попадания до",
                "Попадания после",
                "Чтения до",
                "Чтения после",
                "План до",
                "План после",
            ]
        )
        for key, (query, params) in workload().items():
            title = TITLES[key]
            a, b = results["before"][key], results["after"][key]
            writer.writerow(
                [
                    title,
                    str(a["ms"]).replace(".", ","),
                    str(b["ms"]).replace(".", ","),
                    a["hits"],
                    b["hits"],
                    a["read"],
                    b["read"],
                    a["plan"],
                    b["plan"],
                ]
            )
            delta = (
                f"{(b['ms'] / a['ms'] - 1) * 100:+.3f}%" if a["ms"] else "-"
            )
            lines.append(
                f"| {title} | {a['ms']} | {b['ms']} | "
                f"{a['hits']} / {b['hits']} "
                f"| {a['read']} / {b['read']} | {delta} |"
            )
            values = ", ".join(map(str, params)) or "нет"
            details.extend(
                [
                    "",
                    f"## {title}",
                    "",
                    "~~~sql",
                    query.strip(),
                    "~~~",
                    "",
                    f"Параметры - {values}.",
                    "",
                    f"До - {a['plan']}.",
                    "",
                    f"После - {b['plan']}.",
                    "",
                    f"Долгое сканирование - `{a['scan']}` до "
                    f"и `{b['scan']}` после. "
                    f"Отброшено за цикл - {a['removed']} и {b['removed']}.",
                    "",
                ]
            )
            if key == "write":
                details.append(
                    "Запись дополнительно обновляет индекс истории. "
                    "Все пробные вставки отменены, "
                    "число событий не изменилось."
                )
            else:
                used = (
                    ", ".join(sorted(set(b["indexes"]) & set(INDEXES)))
                    or "нет"
                )
                details.append(
                    f"Получено строк - {counts[key]}. "
                    f"Данные и порядок совпали. "
                    f"Использованные дополнительные индексы - {used}."
                )
    print("\n".join(lines))
    (folder / "benchmark.md").write_text(
        "\n".join(lines + details) + "\n", encoding="utf-8"
    )


def benchmark(size):
    if size < 100000:
        raise ValueError("Минимум 100 000 заказов")
    folder = ROOT / "results/benchmark"
    folder.mkdir(exist_ok=True, parents=True)
    with temporary_database() as name:
        with connect(True, name) as owner:
            build(owner, size)
        info, results, counts = compare(name, size, folder)
    report(folder, info, results, counts)


if __name__ == "__main__":
    benchmark(int(sys.argv[1]) if len(sys.argv) > 1 else 100000)
