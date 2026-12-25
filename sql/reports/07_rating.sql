WITH trips AS (
    SELECT o.courier_id, o.cost,
           EXTRACT(EPOCH FROM h.changed_at - o.created_at) / 60 AS duration
    FROM orders o
    JOIN order_status_history h ON h.order_id = o.id
    WHERE h.status = 'delivered'
), summary AS (
    SELECT courier_id, count(*) AS trips, sum(cost) AS revenue, avg(duration) AS minutes
    FROM trips
    GROUP BY courier_id
)
SELECT rank() OVER (ORDER BY trips DESC, minutes) AS "Место", c.name AS "Курьер",
       trips AS "Доставок", round(minutes, 1) AS "Среднее, мин", revenue AS "Выручка, ₽"
FROM summary s
JOIN couriers c ON c.id = s.courier_id
