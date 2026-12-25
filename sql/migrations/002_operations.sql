ALTER TABLE orders ADD COLUMN IF NOT EXISTS comment varchar(300) NOT NULL DEFAULT '';

CREATE FUNCTION calculate_order_cost(p_tariff integer, p_weight numeric)
RETURNS numeric LANGUAGE plpgsql AS $$
DECLARE
    t tariffs%ROWTYPE;
BEGIN
    SELECT * INTO STRICT t FROM tariffs WHERE id = p_tariff FOR SHARE;
    IF p_weight IS NULL OR p_weight <= 0 THEN
        RAISE EXCEPTION 'Вес должен быть больше нуля';
    END IF;
    RETURN round(t.base + t.per_kg * p_weight, 2);
END;
$$;

CREATE FUNCTION persist_order(
    p_id integer, p_client integer, p_pickup integer, p_dropoff integer,
    p_tariff integer, p_comment text, p_items jsonb
) RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
    previous orders%ROWTYPE;
    total numeric;
    price numeric;
    unchanged boolean;
BEGIN
    IF p_id IS NOT NULL THEN
        SELECT * INTO previous FROM orders
        WHERE id = p_id AND status = 'new' FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Редактировать можно только новый заказ';
        END IF;
    END IF;
    IF p_pickup = p_dropoff THEN
        RAISE EXCEPTION 'Укажите разные адреса отправления и получения' USING ERRCODE = '22023';
    END IF;
    IF p_items IS NULL
       OR jsonb_typeof(p_items) <> 'array'
       OR jsonb_array_length(p_items) = 0 THEN
        RAISE EXCEPTION 'Добавьте хотя бы одну посылку' USING ERRCODE = '22023';
    END IF;

    PERFORM a.id FROM addresses a JOIN districts d ON d.id = a.district_id
    WHERE a.id IN (p_pickup, p_dropoff) ORDER BY a.id FOR SHARE OF a, d;

    SELECT sum(weight) INTO total
    FROM jsonb_to_recordset(p_items) AS i(weight numeric(7,3));
    IF p_id IS NOT NULL AND p_tariff = previous.tariff_id THEN
        SELECT jsonb_agg(jsonb_build_array(description, weight) ORDER BY id) = (
            SELECT jsonb_agg(jsonb_build_array(btrim(item->>'description'),
                                               (item->>'weight')::numeric(7,3)) ORDER BY pos)
            FROM jsonb_array_elements(p_items) WITH ORDINALITY AS input(item, pos)
        ) INTO unchanged
        FROM order_items WHERE order_id = p_id;
        IF unchanged THEN
            UPDATE orders SET client_id = p_client, pickup_id = p_pickup,
                dropoff_id = p_dropoff, comment = p_comment WHERE id = p_id;
            RETURN p_id;
        END IF;
    END IF;

    price := calculate_order_cost(p_tariff, total);
    IF p_id IS NULL THEN
        INSERT INTO orders (client_id, pickup_id, dropoff_id, tariff_id, cost, comment)
        VALUES (p_client, p_pickup, p_dropoff, p_tariff, price, p_comment)
        RETURNING id INTO p_id;
    ELSE
        DELETE FROM order_items WHERE order_id = p_id;
        UPDATE orders SET client_id = p_client, pickup_id = p_pickup,
            dropoff_id = p_dropoff, tariff_id = p_tariff, cost = price,
            comment = p_comment WHERE id = p_id;
    END IF;
    INSERT INTO order_items (order_id, description, weight)
    SELECT p_id, btrim(description), weight
    FROM jsonb_to_recordset(p_items) AS i(description text, weight numeric(7,3));
    RETURN p_id;
END;
$$;

CREATE FUNCTION assign_courier(p_id integer, p_courier integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    PERFORM 1 FROM couriers WHERE id = p_courier AND active FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Курьер недоступен';
    END IF;
    IF EXISTS (
        SELECT 1 FROM orders
        WHERE courier_id = p_courier AND status IN ('assigned', 'transit')
    ) THEN
        RAISE EXCEPTION 'Курьер уже выполняет другой заказ';
    END IF;
    UPDATE orders
    SET courier_id = p_courier, status = 'assigned'
    WHERE id = p_id AND status = 'new';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Заказ уже обработан или удален';
    END IF;
END;
$$;

CREATE FUNCTION change_status(p_id integer, p_status text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    IF p_status NOT IN ('transit', 'cancelled') THEN
        RAISE EXCEPTION 'Недопустимая операция';
    END IF;
    UPDATE orders SET status = p_status WHERE id = p_id AND status <> p_status;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Заказ уже обработан или удален';
    END IF;
END;
$$;

CREATE FUNCTION complete_order(p_id integer, p_amount numeric, p_method text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    PERFORM 1 FROM orders WHERE id = p_id AND status = 'transit' FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Завершить можно только заказ в пути';
    END IF;
    INSERT INTO payments (order_id, amount, method) VALUES (p_id, p_amount, p_method);
    UPDATE orders SET status = 'delivered' WHERE id = p_id;
END;
$$;

CREATE FUNCTION check_transition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'new' THEN
            RAISE EXCEPTION 'Начальный статус заказа должен быть «Создан»';
        END IF;
    ELSIF NOT ((OLD.status = 'new' AND NEW.status IN ('assigned', 'cancelled'))
        OR (OLD.status = 'assigned' AND NEW.status IN ('transit', 'cancelled'))
        OR (OLD.status = 'transit' AND NEW.status = 'delivered'
            AND EXISTS (SELECT 1 FROM payments WHERE order_id = NEW.id AND amount = NEW.cost))) THEN
        RAISE EXCEPTION 'Недопустимый переход между статусами заказа';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER status_guard BEFORE INSERT OR UPDATE OF status ON orders
FOR EACH ROW EXECUTE FUNCTION check_transition();

CREATE FUNCTION record_status() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO order_status_history (order_id, status) VALUES (NEW.id, NEW.status);
    RETURN NEW;
END;
$$;

CREATE TRIGGER status_history AFTER INSERT OR UPDATE OF status ON orders
FOR EACH ROW EXECUTE FUNCTION record_status();

CREATE FUNCTION check_weight() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    capacity numeric;
    total numeric;
BEGIN
    SELECT t.max_kg INTO STRICT capacity FROM orders o JOIN tariffs t ON t.id = o.tariff_id
    WHERE o.id = NEW.order_id FOR UPDATE OF o;
    SELECT sum(weight) INTO total FROM order_items WHERE order_id = NEW.order_id AND id <> NEW.id;
    IF COALESCE(total, 0) + NEW.weight > capacity THEN
        RAISE EXCEPTION 'Превышен допустимый вес по тарифу';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER weight_guard BEFORE INSERT OR UPDATE ON order_items
FOR EACH ROW EXECUTE FUNCTION check_weight();

CREATE FUNCTION check_payment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM orders WHERE id = NEW.order_id AND status = 'transit'
                   AND cost = NEW.amount FOR UPDATE) THEN
        RAISE EXCEPTION 'Проверьте статус заказа и сумму оплаты';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER payment_guard BEFORE INSERT OR UPDATE OF amount, order_id, method ON payments
FOR EACH ROW EXECUTE FUNCTION check_payment();

CREATE FUNCTION write_audit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO audit_log (entity, operation, old_data, new_data)
    VALUES (TG_TABLE_NAME, TG_OP, to_jsonb(OLD), to_jsonb(NEW));
    RETURN NULL;
END;
$$;

CREATE TRIGGER order_audit AFTER INSERT OR UPDATE OR DELETE ON orders
FOR EACH ROW EXECUTE FUNCTION write_audit();
CREATE TRIGGER payment_audit AFTER INSERT OR UPDATE OR DELETE ON payments
FOR EACH ROW EXECUTE FUNCTION write_audit();

CREATE FUNCTION guard_address() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (NEW.district_id, NEW.address) IS DISTINCT FROM (OLD.district_id, OLD.address)
       AND EXISTS (
           SELECT 1 FROM orders WHERE pickup_id = OLD.id OR dropoff_id = OLD.id
       ) THEN
        RAISE EXCEPTION 'Адрес уже указан в заказе. Добавьте новый адрес';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER address_guard BEFORE UPDATE OF address, district_id ON addresses
FOR EACH ROW EXECUTE FUNCTION guard_address();

CREATE FUNCTION guard_district() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.name IS DISTINCT FROM OLD.name AND EXISTS (
        SELECT 1 FROM addresses a
        JOIN orders o ON a.id IN (o.pickup_id, o.dropoff_id)
        WHERE a.district_id = OLD.id
    ) THEN
        RAISE EXCEPTION 'Район используется в заказах. Добавьте новый район';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER district_guard BEFORE UPDATE OF name ON districts
FOR EACH ROW EXECUTE FUNCTION guard_district();

CREATE FUNCTION guard_shift() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT NEW.active AND EXISTS (
        SELECT 1 FROM orders WHERE courier_id = NEW.id AND status IN ('assigned', 'transit')
    ) THEN
        RAISE EXCEPTION 'Сначала завершите текущую доставку';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER shift_guard BEFORE UPDATE OF active ON couriers
FOR EACH ROW EXECUTE FUNCTION guard_shift();

CREATE VIEW v_order_details AS
SELECT o.*, c.name AS client, c.phone, k.name AS courier, t.name AS tariff,
       a.address AS pickup, b.address AS dropoff, d.name AS district, d.id AS district_id
FROM orders o
JOIN clients c ON c.id = o.client_id
LEFT JOIN couriers k ON k.id = o.courier_id
JOIN tariffs t ON t.id = o.tariff_id
JOIN addresses a ON a.id = o.pickup_id
JOIN addresses b ON b.id = o.dropoff_id
JOIN districts d ON d.id = b.district_id;

CREATE VIEW v_available_couriers AS
SELECT c.* FROM couriers c
WHERE c.active AND NOT EXISTS (
    SELECT 1 FROM orders o WHERE o.courier_id = c.id AND o.status IN ('assigned', 'transit')
);

CREATE MATERIALIZED VIEW mv_daily_revenue AS
SELECT (paid_at AT TIME ZONE 'Europe/Moscow')::date AS day, count(*) AS deliveries, sum(amount) AS revenue
FROM payments GROUP BY 1;

CREATE UNIQUE INDEX revenue_day ON mv_daily_revenue (day);

CREATE FUNCTION refresh_revenue() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    REFRESH MATERIALIZED VIEW public.mv_daily_revenue;
END;
$$;
