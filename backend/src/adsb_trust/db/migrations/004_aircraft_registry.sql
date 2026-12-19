-- Phase 11: registration and type of every known aircraft, from the aircraft database readsb uses
-- (tar1090-db, https://github.com/wiedehopf/tar1090-db/tree/csv; `adsbt db import-aircraft-db`).
--
-- Reference data, separate from `aircraft` (the aircraft we have heard, with first and last seen):
-- it holds about 650,000 aircraft, most never heard here. Replaced as a whole on every import.

CREATE TABLE IF NOT EXISTS aircraft_registry (
    icao VARCHAR(7) PRIMARY KEY,
    registration TEXT,
    icao_type TEXT,
    description TEXT,
    year SMALLINT,
    owner TEXT,
    source TEXT NOT NULL,  -- which file and version, e.g. 'tar1090-db csv 5e7dcd5 2026-12-14'
    imported_at TIMESTAMPTZ NOT NULL
);
