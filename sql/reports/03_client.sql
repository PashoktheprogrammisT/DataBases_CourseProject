SELECT o.id AS "Заказ", o.created_at AS "Создан", a.address AS "Куда",
       o.status AS "Статус",
       (SELECT sum(i.weight)
        FROM order_items i WHERE i.order_id = o.id) AS "Вес, кг",
       o.cost AS "Сумма, ₽"
FROM orders o
JOIN addresses a ON a.id = o.dropoff_id
WHERE o.client_id = %s
