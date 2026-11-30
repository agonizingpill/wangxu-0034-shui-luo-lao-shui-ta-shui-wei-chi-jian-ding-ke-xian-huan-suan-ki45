CREATE TABLE water_towers (
    code text PRIMARY KEY,
    station text NOT NULL,
    low_level_mm integer NOT NULL CHECK (low_level_mm >= 0),
    high_level_mm integer NOT NULL CHECK (high_level_mm > low_level_mm)
);
CREATE TABLE gauge_strips (
    code text PRIMARY KEY,
    tower text NOT NULL REFERENCES water_towers(code),
    maker_ref text NOT NULL UNIQUE,
    status text NOT NULL DEFAULT 'staged' CHECK (status IN ('staged','active','retired'))
);
CREATE UNIQUE INDEX one_tower_strip ON gauge_strips(tower) WHERE status='active';
CREATE TABLE rod_checkpoints (
    gauge text NOT NULL REFERENCES gauge_strips(code),
    tick numeric(8,3) NOT NULL CHECK (tick >= 0),
    certified_mm numeric(9,3) NOT NULL CHECK (certified_mm >= 0),
    reference text NOT NULL UNIQUE,
    PRIMARY KEY(gauge,tick),
    UNIQUE(gauge,certified_mm)
);
