CREATE INDEX orders_of_client ON orders (client_id, created_at DESC);
CREATE INDEX orders_by_status ON orders (status, created_at DESC);
CREATE INDEX history_of_order ON order_status_history (order_id, changed_at, id);
