-- Staging -> core: menetlustulemused (london-outcomes).
-- Üks rida = "kuus M sai kuritegu X tulemuse Y". Võti (crime_id, month, outcome).
-- Asukohaveerge core'i ei kanta: need kattuvad kuriteo asukohaga.

-- step: valid_rows
-- key_no = sama võtmega ridade järjekorranumber failis; first_hash = esimese
-- sellise rea räsi (duplikaadi ja vastuolu eristamiseks).
CREATE TEMP TABLE t_outcome ON COMMIT DROP AS
SELECT x.*,
       row_number()  OVER w AS key_no,
       first_value(x.row_hash) OVER w AS first_hash
FROM (
    SELECT s.import_file_id,
           s.source_line_no              AS line_no,
           s.crime_id,
           to_date(s.month, 'YYYY-MM')   AS month,
           s.reported_by,
           s.falls_within,
           s.outcome_type,
           md5(concat_ws('|', s.crime_id, s.month, s.reported_by, s.falls_within,
                         s.longitude, s.latitude, s.location, s.lsoa_code, s.lsoa_name,
                         s.outcome_type)) AS row_hash
    FROM staging.outcomes s
    WHERE NOT EXISTS (
        SELECT 1 FROM ops.data_issue d
        WHERE d.import_file_id = s.import_file_id
          AND d.source_line_no = s.source_line_no
          AND d.severity = 'rejected')
) x
WINDOW w AS (PARTITION BY x.crime_id, x.month, x.outcome_type ORDER BY x.line_no);

-- step: analyze
ANALYZE t_outcome;

-- step: replace_month
-- Failis olevate kuude menetlustulemused asendatakse tervikuna.
DELETE FROM core.outcome
WHERE month IN (SELECT DISTINCT month FROM t_outcome);

-- step: police_force
INSERT INTO core.police_force (name)
SELECT reported_by FROM t_outcome
UNION
SELECT falls_within FROM t_outcome
ON CONFLICT (name) DO NOTHING;

-- step: outcome_category
INSERT INTO core.outcome_category (name)
SELECT DISTINCT outcome_type FROM t_outcome
ON CONFLICT (name) DO NOTHING;

-- step: issue_duplicate_row
-- Täpne duplikaat: eemaldatakse.
INSERT INTO ops.data_issue (import_file_id, source_line_no, issue_code, severity, details)
SELECT import_file_id, line_no, 'duplicate_row', 'info',
       format('Rida on identne varasema reaga (Crime ID %s..., %s, %s). Duplikaat eemaldati.',
              left(crime_id, 12), to_char(month, 'YYYY-MM'), outcome_type)
FROM t_outcome
WHERE key_no > 1 AND row_hash = first_hash;

-- step: issue_conflicting_duplicate
-- Sama võti, kuid muud väärtused (politsei, asukoht) erinevad: jäetakse esimene rida.
INSERT INTO ops.data_issue (import_file_id, source_line_no, issue_code, severity, details)
SELECT import_file_id, line_no, 'conflicting_duplicate', 'warning',
       format('Sama kuriteo, kuu ja tulemusega rida on juba failis, kuid teiste '
              'väärtustega (Crime ID %s...). Jäeti esimene rida.', left(crime_id, 12))
FROM t_outcome
WHERE key_no > 1 AND row_hash <> first_hash;

-- step: outcome
INSERT INTO core.outcome (crime_id, month, outcome_category_id, reported_by_force_id,
                          falls_within_force_id, import_file_id)
SELECT t.crime_id, t.month, oc.outcome_category_id, rf.police_force_id,
       ff.police_force_id, t.import_file_id
FROM t_outcome t
JOIN core.outcome_category oc ON oc.name = t.outcome_type
JOIN core.police_force rf ON rf.name = t.reported_by
JOIN core.police_force ff ON ff.name = t.falls_within
WHERE t.key_no = 1
ON CONFLICT (crime_id, month, outcome_category_id) DO NOTHING;
