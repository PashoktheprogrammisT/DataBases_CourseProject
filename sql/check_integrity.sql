WITH latest AS (
    SELECT DISTINCT ON (order_id) order_id, status
    FROM order_status_history
    ORDER BY order_id, changed_at DESC, id DESC
), violations AS (
    SELECT 'Оплата' AS problem, o.id AS object_id
    FROM orders o LEFT JOIN payments p ON p.order_id = o.id
    WHERE (o.status = 'delivered') <> (p.order_id IS NOT NULL)
       OR p.amount <> o.cost
    UNION ALL
    SELECT 'История статусов', o.id
    FROM orders o LEFT JOIN latest h ON h.order_id = o.id
    WHERE h.status IS DISTINCT FROM o.status
    UNION ALL
    SELECT 'Нет посылок', o.id FROM orders o
    WHERE NOT EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.id)
    UNION ALL
    SELECT 'Совпадение адресов', id FROM orders WHERE pickup_id = dropoff_id
    UNION ALL
    SELECT 'Курьер вне смены', o.id FROM orders o JOIN couriers c ON c.id = o.courier_id
    WHERE o.status IN ('assigned', 'transit') AND NOT c.active
    UNION ALL
    SELECT 'Курьер занят дважды', courier_id FROM orders
    WHERE status IN ('assigned', 'transit')
    GROUP BY courier_id HAVING count(*) > 1
)
SELECT * FROM violations ORDER BY problem, object_id;
