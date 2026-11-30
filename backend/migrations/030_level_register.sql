CREATE TABLE level_handoffs (
    visit text PRIMARY KEY REFERENCES field_visits(code),
    first_reading bigint NOT NULL REFERENCES field_readings(id),
    second_reading bigint NOT NULL REFERENCES field_readings(id),
    interpolated_mm numeric(9,3) NOT NULL CHECK (interpolated_mm >= 0),
    recorded_by text NOT NULL REFERENCES users(username),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (first_reading <> second_reading)
);
