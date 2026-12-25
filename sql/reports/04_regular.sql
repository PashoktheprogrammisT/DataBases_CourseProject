SELECT c.name AS "Клиент", c.phone AS "Телефон",
       count(*) AS "Заказов", sum(o.cost) AS "Сумма, ₽"
FROM clients c
JOIN orders o ON o.client_id = c.id
WHERE o.status <> 'cancelled'
GROUP BY c.id
HAVING count(*) > 5
