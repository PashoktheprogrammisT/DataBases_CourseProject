ALTER TABLE orders
    ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version > 0);

ALTER TABLE clients ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version > 0);
ALTER TABLE couriers ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version > 0);
ALTER TABLE addresses ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version > 0);
ALTER TABLE districts ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version > 0);
ALTER TABLE tariffs ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version > 0);

CREATE FUNCTION advance_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.version := OLD.version + 1;
    RETURN NEW;
END;
$$;

CREATE TRIGGER order_version BEFORE UPDATE ON orders
FOR EACH ROW EXECUTE FUNCTION advance_version();

CREATE TRIGGER client_version BEFORE UPDATE ON clients
FOR EACH ROW EXECUTE FUNCTION advance_version();
CREATE TRIGGER courier_version BEFORE UPDATE ON couriers
FOR EACH ROW EXECUTE FUNCTION advance_version();
CREATE TRIGGER address_version BEFORE UPDATE ON addresses
FOR EACH ROW EXECUTE FUNCTION advance_version();
CREATE TRIGGER district_version BEFORE UPDATE ON districts
FOR EACH ROW EXECUTE FUNCTION advance_version();
CREATE TRIGGER tariff_version BEFORE UPDATE ON tariffs
FOR EACH ROW EXECUTE FUNCTION advance_version();

CREATE FUNCTION save_order(
    p_id integer, p_client integer, p_pickup integer, p_dropoff integer,
    p_tariff integer, p_comment text, p_items jsonb, p_version integer
) RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
    current_version integer;
BEGIN
    IF p_id IS NOT NULL THEN
        SELECT version INTO STRICT current_version FROM orders WHERE id = p_id FOR UPDATE;
        IF current_version IS DISTINCT FROM p_version THEN
            RAISE EXCEPTION 'Заказ уже изменен. Обновите страницу и повторите редактирование.';
        END IF;
    END IF;
    RETURN persist_order(p_id, p_client, p_pickup, p_dropoff, p_tariff, p_comment, p_items);
END;
$$;

CREATE FUNCTION delete_order(p_id integer, p_version integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
    current_order orders%ROWTYPE;
BEGIN
    SELECT * INTO STRICT current_order FROM orders WHERE id = p_id FOR UPDATE;
    IF current_order.version IS DISTINCT FROM p_version THEN
        RAISE EXCEPTION 'Заказ уже изменен. Обновите карточку и проверьте данные перед удалением.';
    END IF;
    IF current_order.status <> 'new' THEN
        RAISE EXCEPTION 'Удалить можно только новый заказ';
    END IF;
    DELETE FROM orders WHERE id = p_id;
END;
$$;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO dispatcher;
GRANT SELECT, INSERT, UPDATE, DELETE ON clients, couriers, addresses, districts, tariffs TO dispatcher;
GRANT SELECT ON orders, order_items, payments, order_status_history, v_order_details,
    v_available_couriers, mv_daily_revenue TO dispatcher;
GRANT EXECUTE ON FUNCTION save_order(integer, integer, integer, integer, integer, text, jsonb, integer),
    delete_order(integer, integer), assign_courier(integer, integer), change_status(integer, text),
    complete_order(integer, numeric, text), refresh_revenue() TO dispatcher;
