WITH times AS (
    SELECT o.id, c.name,
           EXTRACT(EPOCH FROM h.changed_at - o.created_at) / 60 AS minutes
    FROM orders o
    JOIN couriers c ON c.id = o.courier_id
    JOIN order_status_history h ON h.order_id = o.id AND h.status = 'delivered'
)
SELECT id AS "Заказ", name AS "Курьер", round(minutes, 1) AS "Время, мин"
FROM times
WHERE minutes > (SELECT avg(minutes) FROM times)
