-- Staging -> core: isikute ja sõidukite läbiotsimised (london-stop-and-search).
-- Loomulik võti puudub. Identsed read (nt grupi samaaegne läbiotsimine) jäetakse
-- alles; (row_hash, occurrence_no) eristab neid. Korduval impordil asendatakse
-- failis olevate kuude andmed tervikuna.

-- step: valid_rows
CREATE TEMP TABLE t_stop_search ON COMMIT DROP AS
SELECT x.*,
       row_number() OVER (PARTITION BY x.row_hash ORDER BY x.line_no) AS dup_no
FROM (
    SELECT s.import_file_id,
           s.source_line_no                                          AS line_no,
           s.date::timestamptz                                       AS searched_at,
           s.type                                                    AS search_type,
           nullif(s.part_of_a_policing_operation, '')::boolean       AS part_of_policing_operation,
           nullif(s.latitude, '')::numeric(9,6)                      AS latitude,
           nullif(s.longitude, '')::numeric(9,6)                     AS longitude,
           nullif(s.gender, '')                                      AS gender,
           nullif(s.age_range, '')                                   AS age_range,
           nullif(s.self_defined_ethnicity, '')                      AS self_defined_ethnicity,
           nullif(s.officer_defined_ethnicity, '')                   AS officer_defined_ethnicity,
           nullif(s.legislation, '')                                 AS legislation,
           nullif(s.object_of_search, '')                            AS object_of_search,
           s.outcome,
           nullif(s.outcome_linked_to_object_of_search, '')::boolean AS outcome_linked_to_object,
           nullif(s.removal_of_more_than_just_outer_clothing, '')::boolean AS removal_of_outer_clothing,
           md5(concat_ws('|', s.type, s.date, s.part_of_a_policing_operation,
                         s.policing_operation, s.latitude, s.longitude, s.gender,
                         s.age_range, s.self_defined_ethnicity, s.officer_defined_ethnicity,
                         s.legislation, s.object_of_search, s.outcome,
                         s.outcome_linked_to_object_of_search,
                         s.removal_of_more_than_just_outer_clothing)) AS row_hash
    FROM staging.stop_search s
    WHERE NOT EXISTS (
        SELECT 1 FROM ops.data_issue d
        WHERE d.import_file_id = s.import_file_id
          AND d.source_line_no = s.source_line_no
          AND d.severity = 'rejected')
) x;

-- step: analyze
ANALYZE t_stop_search;

-- step: replace_month
DELETE FROM core.stop_search s
USING (SELECT DISTINCT date_trunc('month', searched_at) AS m FROM t_stop_search) f
WHERE s.searched_at >= f.m AND s.searched_at < f.m + interval '1 month';

-- step: search_object
INSERT INTO core.search_object (name)
SELECT DISTINCT object_of_search FROM t_stop_search WHERE object_of_search IS NOT NULL
ON CONFLICT (name) DO NOTHING;

-- step: search_outcome
INSERT INTO core.search_outcome (name)
SELECT DISTINCT outcome FROM t_stop_search
ON CONFLICT (name) DO NOTHING;

-- step: location
-- Läbiotsimistel on ainult koordinaadid. Kui punkt on kuritegude andmetest juba
-- olemas, saab läbiotsimine sealt tänavanime ja LSOA. Uus punkt lisatakse ilma
-- nendeta (kuritegude import täiendab seda hiljem).
INSERT INTO core.location (latitude, longitude)
SELECT DISTINCT latitude, longitude
FROM t_stop_search
WHERE latitude IS NOT NULL
ON CONFLICT (latitude, longitude) DO NOTHING;

-- step: stop_search
INSERT INTO core.stop_search (searched_at, search_type, part_of_policing_operation, location_id,
                              gender, age_range, self_defined_ethnicity, officer_defined_ethnicity,
                              legislation, search_object_id, search_outcome_id,
                              outcome_linked_to_object, removal_of_outer_clothing,
                              row_hash, occurrence_no, import_file_id)
SELECT t.searched_at, t.search_type, t.part_of_policing_operation, l.location_id,
       t.gender, t.age_range, t.self_defined_ethnicity, t.officer_defined_ethnicity,
       t.legislation, so.search_object_id, sr.search_outcome_id,
       t.outcome_linked_to_object, t.removal_of_outer_clothing,
       t.row_hash, t.dup_no, t.import_file_id
FROM t_stop_search t
JOIN core.search_outcome sr ON sr.name = t.outcome
LEFT JOIN core.search_object so ON so.name = t.object_of_search
LEFT JOIN core.location l ON l.latitude = t.latitude AND l.longitude = t.longitude
ON CONFLICT (row_hash, occurrence_no) DO NOTHING;

-- step: issue_identical_rows_kept
INSERT INTO ops.data_issue (import_file_id, issue_code, severity, details)
SELECT min(import_file_id), 'identical_rows_kept', 'info',
       format('%s rida on mõne varasema reaga identsed (nt grupi samaaegne läbiotsimine). '
              'Need jäetakse alles.', count(*))
FROM t_stop_search
WHERE dup_no > 1
HAVING count(*) > 0;
