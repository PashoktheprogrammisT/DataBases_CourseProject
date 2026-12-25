INSERT INTO districts (name) VALUES
    ('Центральный'), ('Северный'), ('Речной'), ('Западный'), ('Южный');
INSERT INTO tariffs (name, base, per_kg, max_kg) VALUES
    ('Стандарт', 200, 30, 10),
    ('Экспресс', 390, 55, 5),
    ('Грузовой', 550, 45, 50);

INSERT INTO addresses (district_id, address)
SELECT 1 + (i - 1) / 20,
    (ARRAY[
        'ул. Садовая', 'пр. Мира', 'ул. Набережная', 'ул. Лесная', 'ул. Парковая'
    ])[(i - 1) / 20 + 1]
    || ', д. ' || (1 + (i - 1) % 20)
FROM generate_series(1, 100) i;

INSERT INTO clients (name, phone)
SELECT
    (ARRAY[
        'Иван', 'Сергей', 'Антон', 'Олег', 'Юрий',
        'Михаил', 'Артем', 'Денис', 'Лев', 'Вадим'
    ])[(i - 1) % 10 + 1]
    || ' ' || (ARRAY[
        'Волков', 'Зайцев', 'Орлов', 'Фролов', 'Громов',
        'Лебедев', 'Смирнов', 'Новиков', 'Котов', 'Быков',
        'Крылов', 'Марков', 'Козлов', 'Дроздов', 'Серов',
        'Петров', 'Белов', 'Соколов', 'Беловский', 'Тихонов'
    ])[(i - 1) / 10 + 1],
    '+7900' || lpad(i::text, 7, '0')
FROM generate_series(1, 200) i;

INSERT INTO couriers (name, phone, active)
SELECT v, '+7910' || lpad(i::text, 7, '0'), i <> 20
FROM unnest(
    ARRAY[
        'Илья Миронов', 'Анна Морозова', 'Матвей Попов',
        'Мария Соколова', 'Павел Смирнов', 'Даниил Ким',
        'Петр Куликов', 'Алиса Белова', 'Алексей Бобров',
        'Ольга Лукина', 'Олег Громов', 'Виктор Носов',
        'Елена Уткина', 'Максим Власов', 'Марк Гусев',
        'Лев Семенов', 'Егор Лапин', 'Полина Осина',
        'Кирилл Сергеев', 'Юлия Мирная'
    ]
) WITH ORDINALITY AS names (v, i);

CREATE TEMP TABLE sample ON COMMIT DROP AS
WITH raw AS (
    SELECT i, current_setting('delivery.size')::integer - i AS n
    FROM generate_series(1, current_setting('delivery.size')::integer) i
)
SELECT
    i,
    n,
    CASE
        WHEN n < 20 THEN
            (ARRAY['new', 'assigned', 'transit', 'new', 'transit'])[n % 5 + 1]
        WHEN i % 11 = 0 THEN 'cancelled'
        ELSE 'delivered'
    END AS state,
    1 + (i * 37 + i / 150) % 150 AS customer,
    1 + (i * 17) % 100 AS src,
    1 + (i * 17 + 1 + i % 99) % 100 AS dst,
    1 + i % 3 AS tariff,
    (1 + i % 40) * 0.1 AS kg,
    current_setting('delivery.seed_at')::timestamptz -
        CASE
            WHEN n < 20 THEN n * INTERVAL '3 minutes'
            ELSE INTERVAL '3 hours' + (n - 20) * INTERVAL '12 minutes'
        END AS ts
FROM raw;

INSERT INTO orders (
    id, client_id, courier_id, pickup_id, dropoff_id,
    tariff_id, created_at, status, cost
)
OVERRIDING SYSTEM VALUE
SELECT
    i,
    customer,
    CASE
        WHEN state IN ('new', 'cancelled') THEN NULL
        WHEN n < 20 THEN 1 + n - n / 5
        ELSE 1 + i % 18
    END,
    src, dst, tariff, ts, state,
    round(t.base + t.per_kg * kg, 2)
FROM sample s
JOIN tariffs t ON t.id = s.tariff
ORDER BY i;

SELECT setval(
    pg_get_serial_sequence('orders', 'id'),
    current_setting('delivery.size')::integer,
    TRUE
);

INSERT INTO order_items (order_id, description, weight)
SELECT i,
       (ARRAY[
        'Документы', 'Книги', 'Одежда', 'Коробка с образцами', 'Запчасти'
    ])[1 + i % 5],
       CASE WHEN i % 7 = 0 THEN kg / 2 ELSE kg END
FROM sample
UNION ALL
SELECT i, 'Дополнительная упаковка', kg / 2
FROM sample
WHERE i % 7 = 0;

INSERT INTO order_status_history (order_id, status, changed_at)
SELECT i, x.stage, ts + x.minutes * INTERVAL '1 minute'
FROM sample
CROSS JOIN LATERAL (
    VALUES ('new', 0, TRUE),
           ('assigned', 1, state IN ('assigned', 'transit', 'delivered')),
           ('transit', 4, state IN ('transit', 'delivered')),
           ('delivered', 20 + i % 100, state = 'delivered'),
           ('cancelled', 7, state = 'cancelled')
) AS x (stage, minutes, enabled)
WHERE x.enabled
ORDER BY i, minutes;

INSERT INTO payments (order_id, amount, method, paid_at)
SELECT id, cost, CASE WHEN id % 3 = 0 THEN 'cash' ELSE 'card' END,
       created_at + (20 + id % 100) * INTERVAL '1 minute'
FROM orders
WHERE status = 'delivered';
