SELECT t.name AS "Тариф", count(o.id) AS "Заказов",
       round(avg(o.cost), 2) AS "Средний чек, ₽",
       COALESCE(sum(o.cost), 0) AS "Выручка, ₽"
FROM tariffs t
LEFT JOIN orders o ON o.tariff_id = t.id AND o.status = 'delivered'
GROUP BY t.id
