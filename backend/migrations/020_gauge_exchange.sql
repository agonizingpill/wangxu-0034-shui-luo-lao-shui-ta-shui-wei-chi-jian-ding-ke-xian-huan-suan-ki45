CREATE TABLE gauge_exchanges (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tower text NOT NULL REFERENCES water_towers(code),
    previous_gauge text REFERENCES gauge_strips(code),
    gauge text NOT NULL UNIQUE REFERENCES gauge_strips(code),
    calibration_job bigint NOT NULL REFERENCES jobs(id),
    seal_ref text NOT NULL UNIQUE,
    installed_by text NOT NULL REFERENCES users(username),
    installed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE field_visits (
    code text PRIMARY KEY,
    exchange_id bigint NOT NULL REFERENCES gauge_exchanges(id),
    slate_ref text NOT NULL UNIQUE,
    opened_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE field_readings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    visit text NOT NULL REFERENCES field_visits(code),
    reader text NOT NULL REFERENCES users(username),
    tick numeric(8,3) NOT NULL CHECK (tick >= 0),
    slip_ref text NOT NULL UNIQUE
);
CREATE INDEX visit_reader ON field_readings(visit,reader,id DESC);
