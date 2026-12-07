-- Dashboardi (Grafana) andmed: reporting vaadete materialiseeritud koopiad.
--
-- Analüüsivaated arvutavad tulemuse igal päringul uuesti (küsimus 4 ~30 s,
-- küsimus 3 ~9 s). Dashboard teeb ühe avamisega kümneid päringuid, seega
-- hoitakse tulemused materialiseeritud vaadetes. Need värskendatakse pärast iga
-- impordi käivitust, kus vähemalt üks fail õnnestus (etl.run_import ->
-- dashboard.refresh()).
--
-- Tõlgendused (mis on süüdistus jne) jäävad reporting vaadetesse; siin on
-- ainult nende koopiad.
--
-- NB: 05 ja 06 faili uuesti käivitamine kustutab (DROP ... CASCADE) ka need
-- materialiseeritud vaated. Pärast neid käivita ka see fail:
--   psql -f sql/init/07_dashboard.sql

DROP SCHEMA IF EXISTS dashboard CASCADE;
CREATE SCHEMA dashboard;
COMMENT ON SCHEMA dashboard IS 'Grafana dashboardi materialiseeritud vaated';

-- Analüüsiküsimused
CREATE MATERIALIZED VIEW dashboard.crime_by_month_area_type AS
SELECT * FROM reporting.crime_by_month_area_type;
CREATE INDEX ON dashboard.crime_by_month_area_type (month);

CREATE MATERIALIZED VIEW dashboard.crime_yoy_by_month AS
SELECT * FROM reporting.crime_yoy_by_month;

CREATE MATERIALIZED VIEW dashboard.crime_yoy_by_month_type AS
SELECT * FROM reporting.crime_yoy_by_month_type;

CREATE MATERIALIZED VIEW dashboard.charge_rate_by_crime_type AS
SELECT * FROM reporting.charge_rate_by_crime_type;

CREATE MATERIALIZED VIEW dashboard.charge_rate_by_month AS
SELECT * FROM reporting.charge_rate_by_month;

CREATE MATERIALIZED VIEW dashboard.time_to_first_outcome AS
SELECT * FROM reporting.time_to_first_outcome;

CREATE MATERIALIZED VIEW dashboard.search_arrest_rate_by_object AS
SELECT * FROM reporting.search_arrest_rate_by_object;

-- Impordi aruandluse aeglasemad vaated (loevad core tabeleid)
CREATE MATERIALIZED VIEW dashboard.core_volume_by_month AS
SELECT * FROM reporting.core_volume_by_month;

CREATE MATERIALIZED VIEW dashboard.data_quality_summary AS
SELECT * FROM reporting.data_quality_summary;

-- Värskendab kõik dashboardi vaated. Kestus täisandmetel ~1 min.
CREATE FUNCTION dashboard.refresh() RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    mv record;
BEGIN
    FOR mv IN SELECT schemaname, matviewname FROM pg_matviews WHERE schemaname = 'dashboard' LOOP
        EXECUTE format('REFRESH MATERIALIZED VIEW %I.%I', mv.schemaname, mv.matviewname);
    END LOOP;
END;
$$;
