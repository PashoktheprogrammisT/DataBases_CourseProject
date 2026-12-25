SELECT id AS "Заказ", created_at AS "Создан", client AS "Клиент", dropoff AS "Куда",
       courier AS "Курьер", status AS "Статус", cost AS "Сумма, ₽"
FROM v_order_details
