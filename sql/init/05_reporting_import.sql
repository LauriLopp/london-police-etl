-- Impordi aruandlus (ülesanne 4): vaated ops skeemi tabelite peale.
-- Impordikuu = kuu, millal import toimus (mitte andmete kuu).
--
-- Kasutus:
--   SELECT * FROM reporting.import_monthly_summary;          -- kuude kaupa
--   SELECT * FROM reporting.import_file_summary WHERE import_month = '2026-12-01';
--   python -m etl.report 2026-12                             -- sama tekstina
--
-- Faili saab uuesti käivitada ka olemasoleval andmebaasil (vaated luuakse uuesti):
--   psql -f sql/init/05_reporting_import.sql

DROP VIEW IF EXISTS reporting.import_file_summary, reporting.import_monthly_summary,
    reporting.import_issue_summary, reporting.import_errors,
    reporting.core_volume_by_month, reporting.data_quality_summary CASCADE;

-- Iga imporditud fail: maht, tulemus ja probleemide arv.
--   rows_added    = core'i lisatud põhiread (kuriteod, tulemused või läbiotsimised);
--   rows_replaced = samade kuude varasemad read, mis asendati (korduv import, parandused);
--   rows_skipped  = failis korduvad või ühendatud read (duplikaadid, sama Crime ID mitu
--                   rida). rows_in_file = rows_rejected + rows_added + rows_skipped.
CREATE VIEW reporting.import_file_summary AS
SELECT f.import_file_id,
       f.import_run_id,
       coalesce(r.trigger, 'manual')                        AS trigger,
       date_trunc('month', f.started_at)::date              AS import_month,
       f.started_at,
       round(extract(epoch FROM f.finished_at - f.started_at)::numeric, 1) AS duration_s,
       f.file_name,
       f.dataset,
       f.status,
       f.months                                             AS data_months,
       f.rows_in_file,
       f.rows_rejected,
       a.rows_added,
       CASE WHEN f.status = 'success' THEN coalesce((f.stats ->> 'replace_month')::int, 0) END
                                                            AS rows_replaced,
       f.rows_in_file - coalesce(f.rows_rejected, 0) - a.rows_added AS rows_skipped,
       coalesce(i.warnings, 0)                              AS warnings,
       coalesce(i.infos, 0)                                 AS infos,
       f.error_message
FROM ops.import_file f
LEFT JOIN ops.import_run r USING (import_run_id)
CROSS JOIN LATERAL (
    SELECT CASE WHEN f.status <> 'success' THEN NULL  -- ebaõnnestunud / vahele jäetud fail
                WHEN f.dataset = 'street'
                     THEN coalesce((f.stats ->> 'crime_identified')::int, 0)
                        + coalesce((f.stats ->> 'crime_anonymous')::int, 0)
                WHEN f.dataset = 'outcomes'    THEN coalesce((f.stats ->> 'outcome')::int, 0)
                WHEN f.dataset = 'stop_search' THEN coalesce((f.stats ->> 'stop_search')::int, 0)
           END AS rows_added
) a
LEFT JOIN (
    SELECT import_file_id,
           count(*) FILTER (WHERE severity = 'warning') AS warnings,
           count(*) FILTER (WHERE severity = 'info')    AS infos
    FROM ops.data_issue
    GROUP BY import_file_id
) i USING (import_file_id);

-- Igakuine kokkuvõte: käivitused, failid, maht, kvaliteet ja vead.
CREATE VIEW reporting.import_monthly_summary AS
WITH runs AS (
    SELECT date_trunc('month', started_at)::date                       AS import_month,
           count(*)                                                    AS runs,
           count(*) FILTER (WHERE files_found = 0)                     AS runs_without_new_files,
           count(*) FILTER (WHERE status IN ('partial', 'failed'))     AS runs_with_errors,
           max(started_at)                                             AS last_run_at
    FROM ops.import_run
    GROUP BY 1
), files AS (
    SELECT import_month,
           count(*)                                        AS files,
           count(*) FILTER (WHERE status = 'success')      AS files_success,
           count(*) FILTER (WHERE status = 'failed')       AS files_failed,
           count(*) FILTER (WHERE status = 'skipped')      AS files_skipped,
           sum(rows_in_file)                               AS rows_in_files,
           sum(rows_rejected)                              AS rows_rejected,
           sum(rows_added)                                 AS rows_added,
           sum(rows_replaced)                              AS rows_replaced,
           sum(warnings)                                   AS warnings
    FROM reporting.import_file_summary
    GROUP BY 1
), months AS (
    SELECT import_month, array_agg(DISTINCT m ORDER BY m) AS data_months
    FROM reporting.import_file_summary, unnest(data_months) AS m
    WHERE status = 'success'
    GROUP BY 1
)
SELECT import_month,
       coalesce(r.runs, 0)                     AS runs,
       coalesce(r.runs_without_new_files, 0)   AS runs_without_new_files,
       coalesce(r.runs_with_errors, 0)         AS runs_with_errors,
       r.last_run_at,
       coalesce(f.files, 0)                    AS files,
       coalesce(f.files_success, 0)            AS files_success,
       coalesce(f.files_failed, 0)             AS files_failed,
       coalesce(f.files_skipped, 0)            AS files_skipped,
       m.data_months,
       coalesce(f.rows_in_files, 0)            AS rows_in_files,
       coalesce(f.rows_rejected, 0)            AS rows_rejected,
       coalesce(f.rows_added, 0)               AS rows_added,
       coalesce(f.rows_replaced, 0)            AS rows_replaced,
       coalesce(f.warnings, 0)                 AS warnings
FROM runs r
FULL JOIN files f USING (import_month)
LEFT JOIN months m USING (import_month);

-- Andmekvaliteedi probleemid koodi ja raskusastme kaupa.
-- NB: ebaõnnestunud faili kirjetaseme probleemid pööratakse koos failiga tagasi;
-- nende kokkuvõte on ops.import_file.stats -> 'row_issues'.
CREATE VIEW reporting.import_issue_summary AS
SELECT date_trunc('month', f.started_at)::date AS import_month,
       f.dataset,
       d.severity,
       d.issue_code,
       count(*)                                AS issues,
       count(DISTINCT d.import_file_id)        AS files,
       min(d.details)                          AS example
FROM ops.data_issue d
JOIN ops.import_file f USING (import_file_id)
GROUP BY 1, 2, 3, 4;

-- Vead: ebaõnnestunud failid ja katkenud käivitused.
-- Andmebaasiühenduse vead, mille korral käivitust ei saanud salvestada, on
-- ainult ajastaja logis (docker compose logs app).
CREATE VIEW reporting.import_errors AS
SELECT date_trunc('month', f.started_at)::date AS import_month,
       f.started_at,
       'file'                                  AS level,
       f.file_name,
       f.dataset,
       f.error_message
FROM ops.import_file f
WHERE f.status = 'failed'
UNION ALL
SELECT date_trunc('month', r.started_at)::date,
       r.started_at,
       'run',
       NULL,
       NULL,
       r.error_message
FROM ops.import_run r
WHERE r.status = 'failed' AND r.error_message IS NOT NULL;

-- Andmemaht core'is andmete kuu kaupa. Puuduv või järsult väiksem kuu viitab
-- puudulikule impordile.
CREATE VIEW reporting.core_volume_by_month AS
WITH c AS (SELECT month, count(*) AS crimes FROM core.crime GROUP BY 1),
     o AS (SELECT month, count(*) AS outcomes FROM core.outcome GROUP BY 1),
     s AS (SELECT date_trunc('month', searched_at)::date AS month, count(*) AS stop_searches
           FROM core.stop_search GROUP BY 1)
SELECT month AS data_month,
       coalesce(c.crimes, 0)        AS crimes,
       coalesce(o.outcomes, 0)      AS outcomes,
       coalesce(s.stop_searches, 0) AS stop_searches
FROM c
FULL JOIN o USING (month)
FULL JOIN s USING (month);

-- Andmestike vahelised kvaliteedikontrollid core'i andmetel. Neid ei tehta
-- impordi ajal, sest tulemused võivad saabuda enne kuritegu (andmed saabuvad
-- eri failides) ja kontroll annaks valehäireid.
CREATE VIEW reporting.data_quality_summary AS
SELECT 'outcome_without_crime' AS check_code,
       'Menetlustulemus, mille kuritegu andmetes ei ole (nt registreeritud enne andmete algust)' AS description,
       count(*) AS rows
FROM core.outcome o
WHERE NOT EXISTS (SELECT 1 FROM core.crime c WHERE c.crime_id = o.crime_id)
UNION ALL
SELECT 'outcome_before_crime',
       'Menetlustulemuse kuu on varasem kui kuriteo registreerimise kuu',
       count(*)
FROM core.outcome o
JOIN core.crime c ON c.crime_id = o.crime_id
WHERE o.month < c.month
UNION ALL
SELECT 'crime_without_location',
       'Kuriteol puudub asukoht (lähteandmetes "No Location")',
       count(*)
FROM core.crime
WHERE location_id IS NULL
UNION ALL
SELECT 'crime_multiple_types',
       'Kuriteol on mitu kuriteoliiki (vt core.crime_crime_type)',
       count(*)
FROM (SELECT crime_key FROM core.crime_crime_type GROUP BY 1 HAVING count(*) > 1) x
UNION ALL
SELECT 'location_without_lsoa',
       'Asukoht ainult läbiotsimiste andmetest, LSOA ja tänavanimi puuduvad',
       count(*)
FROM core.location
WHERE lsoa_code IS NULL;
