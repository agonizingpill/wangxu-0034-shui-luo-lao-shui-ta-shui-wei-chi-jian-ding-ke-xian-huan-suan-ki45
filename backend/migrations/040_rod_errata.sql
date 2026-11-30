CREATE TABLE rod_errata (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    gauge text NOT NULL REFERENCES gauge_strips(code),
    sequence integer NOT NULL,
    tick numeric(8,3) NOT NULL CHECK (tick >= 0),
    previous_mm numeric(9,3) NOT NULL CHECK (previous_mm >= 0),
    corrected_mm numeric(9,3) NOT NULL CHECK (corrected_mm >= 0),
    reference text NOT NULL,
    recorded_by text NOT NULL REFERENCES users(username),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(gauge, sequence)
);
CREATE INDEX rod_errata_gauge ON rod_errata(gauge, sequence DESC);
ALTER TABLE gauge_strips ADD COLUMN hold_errata integer;
ALTER TABLE field_readings ADD COLUMN calibration_job bigint REFERENCES jobs(id);
ALTER TABLE level_handoffs ADD COLUMN calibration_job bigint REFERENCES jobs(id);
