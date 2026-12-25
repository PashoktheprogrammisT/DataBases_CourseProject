CREATE TABLE clients (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(100) NOT NULL CHECK (length(btrim(name)) >= 2),
    phone varchar(12) NOT NULL UNIQUE CHECK (phone ~ '^[+]7[0-9]{10}$')
);

CREATE TABLE couriers (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(100) NOT NULL CHECK (length(btrim(name)) >= 2),
    phone varchar(12) NOT NULL UNIQUE CHECK (phone ~ '^[+]7[0-9]{10}$'),
    active boolean NOT NULL DEFAULT TRUE
);

CREATE TABLE districts (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(80) NOT NULL UNIQUE CHECK (length(btrim(name)) >= 2)
);

CREATE TABLE addresses (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    district_id integer NOT NULL REFERENCES districts ON DELETE RESTRICT ON UPDATE RESTRICT,
    address varchar(150) NOT NULL CHECK (length(btrim(address)) >= 3),
    UNIQUE (district_id, address)
);

CREATE TABLE tariffs (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(80) NOT NULL UNIQUE CHECK (length(btrim(name)) >= 2),
    base numeric(9, 2) NOT NULL CHECK (base > 0 AND base <= 100000),
    per_kg numeric(8, 2) NOT NULL CHECK (per_kg BETWEEN 0 AND 10000),
    max_kg numeric(7, 3) NOT NULL CHECK (max_kg > 0 AND max_kg <= 1000)
);

CREATE TABLE orders (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id integer NOT NULL REFERENCES clients ON DELETE RESTRICT ON UPDATE RESTRICT,
    courier_id integer REFERENCES couriers ON DELETE RESTRICT ON UPDATE RESTRICT,
    pickup_id integer NOT NULL REFERENCES addresses ON DELETE RESTRICT ON UPDATE RESTRICT,
    dropoff_id integer NOT NULL REFERENCES addresses ON DELETE RESTRICT ON UPDATE RESTRICT,
    tariff_id integer NOT NULL REFERENCES tariffs ON DELETE RESTRICT ON UPDATE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    status varchar(12) NOT NULL DEFAULT 'new'
        CHECK (status IN ('new', 'assigned', 'transit', 'delivered', 'cancelled')),
    cost numeric(12, 2) NOT NULL CHECK (cost > 0 AND cost < 100000000),
    CHECK (pickup_id <> dropoff_id),
    CHECK ((status = 'new' AND courier_id IS NULL) OR status = 'cancelled'
           OR (status IN ('assigned', 'transit', 'delivered') AND courier_id IS NOT NULL))
);

CREATE UNIQUE INDEX one_active_order ON orders (courier_id) WHERE status IN ('assigned', 'transit');

CREATE TABLE order_items (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id integer NOT NULL REFERENCES orders ON DELETE CASCADE ON UPDATE RESTRICT,
    description varchar(100) NOT NULL CHECK (btrim(description) <> ''),
    weight numeric(7, 3) NOT NULL CHECK (weight > 0 AND weight <= 1000)
);

CREATE INDEX items_by_order ON order_items (order_id);

CREATE TABLE payments (
    order_id integer PRIMARY KEY REFERENCES orders ON DELETE RESTRICT ON UPDATE RESTRICT,
    amount numeric(12, 2) NOT NULL CHECK (amount > 0 AND amount < 100000000),
    method varchar(12) NOT NULL CHECK (method IN ('cash', 'card')),
    paid_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE order_status_history (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id integer NOT NULL REFERENCES orders ON DELETE CASCADE ON UPDATE RESTRICT,
    status varchar(12) NOT NULL CHECK (status IN ('new', 'assigned', 'transit', 'delivered', 'cancelled')),
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE audit_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    entity text NOT NULL,
    operation text NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor text NOT NULL DEFAULT session_user,
    old_data jsonb,
    new_data jsonb
);
