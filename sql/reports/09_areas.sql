SELECT d.name AS "Район", count(o.id) AS "Доставок",
       COALESCE(sum(o.cost), 0) AS "Выручка, ₽"
FROM districts d
LEFT JOIN addresses a ON a.district_id = d.id
LEFT JOIN orders o ON o.dropoff_id = a.id AND o.status = 'delivered'
GROUP BY d.id
