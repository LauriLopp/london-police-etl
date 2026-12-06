-- Staging -> core: registreeritud kuriteod (london-street).
-- Käivitatakse sammude kaupa (etl/transform.py) samas transaktsioonis, kus fail
-- laaditi staging'usse.
--
-- Korduv import: failis olevate kuude andmed asendatakse tervikuna (kustuta +
-- lisa samas transaktsioonis). Nii jõuavad core'i ka allika parandused ning sama
-- kuu uuesti importimine ei tekita duplikaate. Klassifikaatoreid ja asukohti ei
-- kustutata.

-- step: valid_rows
-- Tagasi lükatud read (ops.data_issue, severity = 'rejected') jäetakse vahele.
-- Tüübiteisendused ei saa ebaõnnestuda, sest Pythoni kontroll on vormingu juba
-- kontrollinud. dup_no = identsete ridade järjekorranumber failis.
CREATE TEMP TABLE t_street ON COMMIT DROP AS
SELECT x.*,
       row_number() OVER (PARTITION BY x.row_hash ORDER BY x.line_no) AS dup_no
FROM (
    SELECT s.import_file_id,
           s.source_line_no                        AS line_no,
           nullif(s.crime_id, '')                  AS crime_id,
           to_date(s.month, 'YYYY-MM')             AS month,
           s.reported_by,
           s.falls_within,
           nullif(s.latitude, '')::numeric(9,6)    AS latitude,
           nullif(s.longitude, '')::numeric(9,6)   AS longitude,
           -- 'No Location' tähendab asukoha puudumist (siis puuduvad ka koordinaadid)
           CASE WHEN s.latitude <> '' THEN nullif(s.location, '') END AS location_name,
           nullif(s.lsoa_code, '')                 AS lsoa_code,
           nullif(s.lsoa_name, '')                 AS lsoa_name,
           s.crime_type,
           nullif(s.last_outcome_category, '')     AS last_outcome_category,
           md5(concat_ws('|', s.crime_id, s.month, s.reported_by, s.falls_within,
                         s.longitude, s.latitude, s.location, s.lsoa_code, s.lsoa_name,
                         s.crime_type, s.last_outcome_category, s.context)) AS row_hash
    FROM staging.street s
    WHERE NOT EXISTS (
        SELECT 1 FROM ops.data_issue d
        WHERE d.import_file_id = s.import_file_id
          AND d.source_line_no = s.source_line_no
          AND d.severity = 'rejected')
) x;

-- step: analyze
ANALYZE t_street;

-- step: replace_month
-- Failis olevate kuude kuriteod kustutatakse (crime_crime_type kustub kaasa,
-- ON DELETE CASCADE). Menetlustulemused jäävad alles: neil välisvõtit pole.
DELETE FROM core.crime
WHERE month IN (SELECT DISTINCT month FROM t_street);

-- === Klassifikaatorid ======================================================

-- step: police_force
INSERT INTO core.police_force (name)
SELECT reported_by FROM t_street
UNION
SELECT falls_within FROM t_street
ON CONFLICT (name) DO NOTHING;

-- step: crime_type
INSERT INTO core.crime_type (name)
SELECT DISTINCT crime_type FROM t_street
ON CONFLICT (name) DO NOTHING;

-- step: outcome_category
INSERT INTO core.outcome_category (name)
SELECT DISTINCT last_outcome_category FROM t_street WHERE last_outcome_category IS NOT NULL
ON CONFLICT (name) DO NOTHING;

-- step: local_authority
-- LSOA nimi on kujul 'omavalitsus 000A' (kontrollitud Pythonis).
INSERT INTO core.local_authority (name)
SELECT DISTINCT regexp_replace(lsoa_name, ' [0-9]{3}[A-Z]$', '')
FROM t_street WHERE lsoa_name IS NOT NULL
ON CONFLICT (name) DO NOTHING;

-- step: issue_lsoa_name_conflict
-- LSOA kood on andmebaasis juba olemas, kuid teise nimega. Jäetakse olemasolev nimi.
INSERT INTO ops.data_issue (import_file_id, source_line_no, issue_code, severity, column_name, details)
SELECT DISTINCT ON (t.lsoa_code)
       t.import_file_id, t.line_no, 'lsoa_name_conflict', 'warning', 'LSOA name',
       format('LSOA %s nimi andmebaasis on "%s", failis "%s". Jäeti andmebaasi nimi.',
              t.lsoa_code, l.lsoa_name, t.lsoa_name)
FROM t_street t
JOIN core.lsoa l ON l.lsoa_code = t.lsoa_code
WHERE l.lsoa_name <> t.lsoa_name
ORDER BY t.lsoa_code, t.line_no;

-- step: lsoa
INSERT INTO core.lsoa (lsoa_code, lsoa_name, local_authority_id)
SELECT DISTINCT ON (t.lsoa_code) t.lsoa_code, t.lsoa_name, la.local_authority_id
FROM t_street t
JOIN core.local_authority la ON la.name = regexp_replace(t.lsoa_name, ' [0-9]{3}[A-Z]$', '')
WHERE t.lsoa_code IS NOT NULL
ORDER BY t.lsoa_code, t.line_no
ON CONFLICT (lsoa_code) DO NOTHING;

-- === Asukohad ==============================================================

-- step: issue_location_lsoa_conflict
-- Punkt on andmebaasis juba olemas, kuid teise LSOA-ga. Jäetakse olemasolev LSOA.
INSERT INTO ops.data_issue (import_file_id, source_line_no, issue_code, severity, column_name, details)
SELECT DISTINCT ON (t.latitude, t.longitude)
       t.import_file_id, t.line_no, 'location_lsoa_conflict', 'warning', 'LSOA code',
       format('Punkt (%s, %s) kuulub andmebaasis LSOA-sse %s, failis %s. Jäeti andmebaasi väärtus.',
              t.latitude, t.longitude, l.lsoa_code, t.lsoa_code)
FROM t_street t
JOIN core.location l ON l.latitude = t.latitude AND l.longitude = t.longitude
WHERE l.lsoa_code <> t.lsoa_code
ORDER BY t.latitude, t.longitude, t.line_no;

-- step: location
-- Sama punkti kohta eelistatakse tavalise kirjapildiga nime suurtähtedes nimele
-- ('On or near Stone Buildings', mitte 'On or near STONE BUILDINGS').
-- Olemasolevale punktile lisatakse puuduv nimi või LSOA (nt kui punkt tuli
-- varem läbiotsimiste andmetest) ja suurtähtedes nimi asendatakse.
INSERT INTO core.location AS l (latitude, longitude, location_name, lsoa_code)
SELECT DISTINCT ON (latitude, longitude) latitude, longitude, location_name, lsoa_code
FROM t_street
WHERE latitude IS NOT NULL
ORDER BY latitude, longitude, core.is_all_caps_location(location_name), line_no
ON CONFLICT (latitude, longitude) DO UPDATE
SET location_name = CASE
        WHEN l.location_name IS NULL
          OR (core.is_all_caps_location(l.location_name)
              AND NOT core.is_all_caps_location(EXCLUDED.location_name))
        THEN EXCLUDED.location_name
        ELSE l.location_name END,
    lsoa_code = coalesce(l.lsoa_code, EXCLUDED.lsoa_code)
WHERE (l.location_name IS NULL AND EXCLUDED.location_name IS NOT NULL)
   OR (l.lsoa_code IS NULL AND EXCLUDED.lsoa_code IS NOT NULL)
   OR (core.is_all_caps_location(l.location_name)
       AND NOT core.is_all_caps_location(EXCLUDED.location_name));

-- === Identifikaatoriga kuriteod ============================================

-- step: crime_pick
-- Üks rida Crime ID kohta. Kui sama ID ridade "Last outcome category" erineb,
-- eelistatakse päris tulemust vahestaatusele. Vahestaatused on 4 kategooriat,
-- mida menetlustulemuste failis ei esine. Muidu valitakse faili esimene rida.
CREATE TEMP TABLE t_crime_pick ON COMMIT DROP AS
SELECT DISTINCT ON (crime_id) *
FROM t_street
WHERE crime_id IS NOT NULL
ORDER BY crime_id,
         last_outcome_category IS NULL,
         last_outcome_category IN ('Status update unavailable', 'Under investigation',
                                   'Awaiting court outcome', 'Court result unavailable'),
         line_no;

-- step: issue_duplicate_row
INSERT INTO ops.data_issue (import_file_id, source_line_no, issue_code, severity, details)
SELECT import_file_id, line_no, 'duplicate_row', 'info',
       format('Rida on identne varasema reaga (Crime ID %s...). Duplikaat eemaldati.', left(crime_id, 12))
FROM t_street
WHERE crime_id IS NOT NULL AND dup_no > 1;

-- step: issue_conflicting_last_outcome
INSERT INTO ops.data_issue (import_file_id, source_line_no, issue_code, severity, column_name, details)
SELECT t.import_file_id, t.line_no, 'conflicting_last_outcome', 'warning', 'Last outcome category',
       format('Sama Crime ID real %s on "%s", sel real "%s". Core''i jäi "%s".',
              p.line_no, coalesce(p.last_outcome_category, '-'),
              coalesce(t.last_outcome_category, '-'), coalesce(p.last_outcome_category, '-'))
FROM t_street t
JOIN t_crime_pick p ON p.crime_id = t.crime_id
WHERE t.last_outcome_category IS DISTINCT FROM p.last_outcome_category;

-- step: issue_conflicting_attributes
-- Kuriteo tasandi väärtused (kuu, politsei, asukoht) peaksid sama ID ridadel kattuma.
INSERT INTO ops.data_issue (import_file_id, source_line_no, issue_code, severity, details)
SELECT t.import_file_id, t.line_no, 'conflicting_attributes', 'warning',
       format('Kuu, politsei või asukoht erineb sama Crime ID reast %s. Core''i jäi rida %s.',
              p.line_no, p.line_no)
FROM t_street t
JOIN t_crime_pick p ON p.crime_id = t.crime_id
WHERE (t.month, t.reported_by, t.falls_within, t.latitude, t.longitude)
      IS DISTINCT FROM (p.month, p.reported_by, p.falls_within, p.latitude, p.longitude);

-- step: issue_multiple_crime_types
-- Ei ole viga: üks juhtum võib hõlmata mitut kuriteoliiki. Kõik liigid säilivad
-- tabelis crime_crime_type.
INSERT INTO ops.data_issue (import_file_id, source_line_no, issue_code, severity, column_name, details)
SELECT min(import_file_id), min(line_no), 'multiple_crime_types', 'info', 'Crime type',
       format('Crime ID %s... liigid: %s', left(crime_id, 12),
              string_agg(DISTINCT crime_type, ', '))
FROM t_street
WHERE crime_id IS NOT NULL
GROUP BY crime_id
HAVING count(DISTINCT crime_type) > 1;

-- step: issue_crime_id_in_other_month
-- Crime ID on juba olemas mõnes teises kuus (mida see fail ei asenda).
-- Rida jäetakse vahele, sest Crime ID on unikaalne.
INSERT INTO ops.data_issue (import_file_id, source_line_no, issue_code, severity, column_name, details)
SELECT p.import_file_id, p.line_no, 'crime_id_in_other_month', 'warning', 'Crime ID',
       format('Crime ID %s... on andmebaasis juba kuus %s, failis %s. Rida jäeti vahele.',
              left(p.crime_id, 12), to_char(c.month, 'YYYY-MM'), to_char(p.month, 'YYYY-MM'))
FROM t_crime_pick p
JOIN core.crime c ON c.crime_id = p.crime_id;

-- step: crime_identified
INSERT INTO core.crime (crime_id, month, reported_by_force_id, falls_within_force_id,
                        last_outcome_category_id, location_id, import_file_id)
SELECT p.crime_id, p.month, rf.police_force_id, ff.police_force_id,
       oc.outcome_category_id, l.location_id, p.import_file_id
FROM t_crime_pick p
JOIN core.police_force rf ON rf.name = p.reported_by
JOIN core.police_force ff ON ff.name = p.falls_within
LEFT JOIN core.outcome_category oc ON oc.name = p.last_outcome_category
LEFT JOIN core.location l ON l.latitude = p.latitude AND l.longitude = p.longitude
ON CONFLICT (crime_id) DO NOTHING;

-- step: crime_type_identified
INSERT INTO core.crime_crime_type (crime_key, crime_type_id)
SELECT DISTINCT c.crime_key, ct.crime_type_id
FROM t_street t
JOIN core.crime c ON c.crime_id = t.crime_id
JOIN core.crime_type ct ON ct.name = t.crime_type
WHERE t.crime_id IS NOT NULL
ON CONFLICT DO NOTHING;

-- === Identifikaatorita kuriteod (antisotsiaalne käitumine) =================

-- step: crime_anonymous
-- Identsed read on eraldi juhtumid (asukoht on anonüümitud, aeg kuu täpsusega)
-- ja jäetakse alles. (row_hash, occurrence_no) on rea püsiv tunnus, mis eristab
-- identseid ridu.
INSERT INTO core.crime (month, reported_by_force_id, falls_within_force_id,
                        last_outcome_category_id, location_id, row_hash, occurrence_no,
                        import_file_id)
SELECT t.month, rf.police_force_id, ff.police_force_id, oc.outcome_category_id,
       l.location_id, t.row_hash, t.dup_no, t.import_file_id
FROM t_street t
JOIN core.police_force rf ON rf.name = t.reported_by
JOIN core.police_force ff ON ff.name = t.falls_within
LEFT JOIN core.outcome_category oc ON oc.name = t.last_outcome_category
LEFT JOIN core.location l ON l.latitude = t.latitude AND l.longitude = t.longitude
WHERE t.crime_id IS NULL
ON CONFLICT (row_hash, occurrence_no) DO NOTHING;

-- step: crime_type_anonymous
INSERT INTO core.crime_crime_type (crime_key, crime_type_id)
SELECT c.crime_key, ct.crime_type_id
FROM t_street t
JOIN core.crime c ON c.row_hash = t.row_hash AND c.occurrence_no = t.dup_no
JOIN core.crime_type ct ON ct.name = t.crime_type
WHERE t.crime_id IS NULL
ON CONFLICT DO NOTHING;

-- step: issue_identical_rows_kept
INSERT INTO ops.data_issue (import_file_id, issue_code, severity, details)
SELECT min(import_file_id), 'identical_rows_kept', 'info',
       format('%s identifikaatorita rida on mõne varasema reaga identsed. Need loetakse '
              'eraldi juhtumiteks ja jäetakse alles.', count(*))
FROM t_street
WHERE crime_id IS NULL AND dup_no > 1
HAVING count(*) > 0;
