-- PostgreSQL schema. Same tables and rules as schema_sqlite.sql.
-- Dates and times are stored as ISO text ('2026-08-17', '09:00') so the SQL used
-- by the application is identical on SQLite and PostgreSQL. (A production system
-- would use the native DATE and TIME types; text keeps this project simple.)

CREATE TABLE IF NOT EXISTS dentists (
    id   INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS patients (
    id    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name  TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE
);

-- One row per bookable 30-minute slot of one dentist.
-- The UNIQUE constraint makes slot generation safe to repeat.
CREATE TABLE IF NOT EXISTS slots (
    id         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dentist_id INTEGER NOT NULL REFERENCES dentists (id),
    slot_date  TEXT NOT NULL,
    start_time TEXT NOT NULL,
    UNIQUE (dentist_id, slot_date, start_time)
);

CREATE TABLE IF NOT EXISTS bookings (
    id           INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slot_id      INTEGER NOT NULL REFERENCES slots (id),
    patient_id   INTEGER NOT NULL REFERENCES patients (id),
    status       TEXT NOT NULL DEFAULT 'confirmed'
                 CHECK (status IN ('confirmed', 'cancelled')),
    created_at   TIMESTAMPTZ NOT NULL,
    cancelled_at TIMESTAMPTZ
);

-- Double-booking guard: a slot can have many cancelled bookings,
-- but only one confirmed booking at a time.
CREATE UNIQUE INDEX IF NOT EXISTS one_confirmed_booking_per_slot
    ON bookings (slot_id) WHERE status = 'confirmed';

CREATE INDEX IF NOT EXISTS slots_by_date ON slots (slot_date);
