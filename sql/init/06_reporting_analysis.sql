-- Analüüsivaated (ülesanne 5): vastused viiele küsimusele.
-- Tõlgendusreeglid (mis on süüdistus, vahistamine jne) on siin, mitte core'is.
-- Kunstlikud read on sulgudes: '(kõik)' = kokku, '(teadmata)' = väärtus puudub.
--
-- Faili saab uuesti käivitada ka olemasoleval andmebaasil (vaated luuakse uuesti):
--   psql -f sql/init/06_reporting_analysis.sql

DROP VIEW IF EXISTS reporting.crime_charged, reporting.crime_by_month_area_type, reporting.crime_yoy_by_month,
    reporting.crime_yoy_by_month_type, reporting.charge_rate_by_crime_type,
    reporting.charge_rate_by_month, reporting.time_to_first_outcome,
    reporting.search_arrest_rate_by_object CASCADE;


-- =========================================================================
-- 1. Kui palju kuritegusid registreeritakse kuude, piirkondade ja
--    kuriteoliikide lõikes?
-- =========================================================================
-- Piirkond = omavalitsus (Londonis linnaosa), tuletatud LSOA nimest.
-- NB: kuritegu, millel on mitu liiki, loetakse iga liigi all. Liikide summa on
-- seetõttu ~0,7% suurem kui kuritegude arv; koguarv on vaates
-- crime_yoy_by_month (loetud tabelist core.crime).
CREATE VIEW reporting.crime_by_month_area_type AS
SELECT c.month,
       coalesce(la.name, '(teadmata)') AS area,
       ct.name                         AS crime_type,
       count(*)                        AS crimes
FROM core.crime c
JOIN core.crime_crime_type cct ON cct.crime_key = c.crime_key
JOIN core.crime_type ct        ON ct.crime_type_id = cct.crime_type_id
LEFT JOIN core.location l      ON l.location_id = c.location_id
LEFT JOIN core.lsoa ls         ON ls.lsoa_code = l.lsoa_code
LEFT JOIN core.local_authority la ON la.local_authority_id = ls.local_authority_id
GROUP BY 1, 2, 3;


-- =========================================================================
-- 2. Kuidas on registreeritud kuritegude arv muutunud võrreldes eelmise
--    aasta sama kuuga?
-- =========================================================================
-- Võrdlus tehakse kuupäeva järgi (month - 1 aasta), mitte eelmise rea järgi,
-- et puuduv kuu ei nihutaks võrdlust. Esimese andmeaasta kuudel võrdlus puudub.
CREATE VIEW reporting.crime_yoy_by_month AS
WITH m AS (
    SELECT month, count(*) AS crimes FROM core.crime GROUP BY month
)
SELECT cur.month,
       cur.crimes,
       prev.crimes                                                       AS crimes_prev_year,
       cur.crimes - prev.crimes                                          AS change,
       round(100.0 * (cur.crimes - prev.crimes) / nullif(prev.crimes, 0), 1) AS change_pct
FROM m cur
LEFT JOIN m prev ON prev.month = cur.month - interval '1 year';

-- Sama kuriteoliikide kaupa.
CREATE VIEW reporting.crime_yoy_by_month_type AS
WITH m AS (
    SELECT c.month, ct.name AS crime_type, count(*) AS crimes
    FROM core.crime c
    JOIN core.crime_crime_type cct ON cct.crime_key = c.crime_key
    JOIN core.crime_type ct        ON ct.crime_type_id = cct.crime_type_id
    GROUP BY 1, 2
)
SELECT cur.month,
       cur.crime_type,
       cur.crimes,
       prev.crimes                                                       AS crimes_prev_year,
       cur.crimes - prev.crimes                                          AS change,
       round(100.0 * (cur.crimes - prev.crimes) / nullif(prev.crimes, 0), 1) AS change_pct
FROM m cur
LEFT JOIN m prev ON prev.crime_type = cur.crime_type
                AND prev.month = cur.month - interval '1 year';


-- =========================================================================
-- 3. Kui suur osa identifikaatoriga kuritegudest on viinud süüdistuse
--    esitamiseni?
-- =========================================================================
-- Alus: kuriteod, millel on Crime ID (kuritegude failist).
-- Süüdistus: kuriteol on menetlustulemus
--   * 'Suspect charged' või 'Suspect charged as part of another case', või
--   * kohtulahend (nt 'Offender sent to prison', 'Defendant found not guilty'),
--     mis on saadud registreerimise kuul või hiljem: kohtusse jõuab ainult
--     süüdistusega kuritegu. Varasemad kohtulahendid on valesti sobitatud
--     (README, "Andmekvaliteet", probleem 9).
-- Praegustes andmetes on kõigil 151 485 kohtulahendiga kuriteol ka süüdistuse
-- tulemus, seega lisab kohtulahendi reegel 0 kuritegu. Kohtulahendid ilma
-- süüdistuseta (2 273 kuritegu) kuuluvad kuritegudele, mis registreeriti enne
-- andmete algust (2014-06) ja mida kuritegude failis ei ole; need ei ole alusesse
-- arvatud. Reegel tagab, et süüdistus ei jää arvestamata, kui tulevases failis
-- süüdistuse rida puudub.
-- NB: viimaste kuude kuritegude menetlus võib veel kesta, seega on nende
-- osakaal madalam (vt charge_rate_by_month).
CREATE VIEW reporting.crime_charged AS
SELECT DISTINCT c.crime_key
FROM core.crime c
JOIN core.outcome o           ON o.crime_id = c.crime_id
JOIN core.outcome_category oc ON oc.outcome_category_id = o.outcome_category_id
WHERE oc.name IN ('Suspect charged', 'Suspect charged as part of another case')
   OR (o.month >= c.month
       AND oc.name IN ('Defendant sent to Crown Court', 'Defendant found not guilty',
                       'Court case unable to proceed', 'Offender sent to prison',
                       'Offender given suspended prison sentence',
                       'Offender given community sentence', 'Offender fined',
                       'Offender ordered to pay compensation', 'Offender deprived of property',
                       'Offender given conditional discharge', 'Offender given absolute discharge',
                       'Offender otherwise dealt with'));

CREATE VIEW reporting.charge_rate_by_crime_type AS
WITH base AS (
    SELECT c.crime_key, ch.crime_key IS NOT NULL AS is_charged
    FROM core.crime c
    LEFT JOIN reporting.crime_charged ch ON ch.crime_key = c.crime_key
    WHERE c.crime_id IS NOT NULL
)
SELECT '(kõik)'                                                    AS crime_type,
       count(*)                                                    AS identified_crimes,
       count(*) FILTER (WHERE is_charged)                          AS charged_crimes,
       round(100.0 * count(*) FILTER (WHERE is_charged) / count(*), 2) AS charge_rate_pct
FROM base
UNION ALL
SELECT ct.name,
       count(*),
       count(*) FILTER (WHERE b.is_charged),
       round(100.0 * count(*) FILTER (WHERE b.is_charged) / count(*), 2)
FROM base b
JOIN core.crime_crime_type cct ON cct.crime_key = b.crime_key
JOIN core.crime_type ct        ON ct.crime_type_id = cct.crime_type_id
GROUP BY ct.name;

-- Sama kuriteo registreerimise kuu kaupa.
CREATE VIEW reporting.charge_rate_by_month AS
SELECT c.month,
       count(*)                                                        AS identified_crimes,
       count(ch.crime_key)                                             AS charged_crimes,
       round(100.0 * count(ch.crime_key) / count(*), 2)                AS charge_rate_pct
FROM core.crime c
LEFT JOIN reporting.crime_charged ch ON ch.crime_key = c.crime_key
WHERE c.crime_id IS NOT NULL
GROUP BY c.month;


-- =========================================================================
-- 4. Kui palju aega kulub keskmiselt kuriteo registreerimisest esimese
--    menetlustulemuseni?
-- =========================================================================
-- Andmed on kuu täpsusega, seega on aeg kuudes: esimese tulemuse kuu miinus
-- kuriteo kuu (0 = samas kuus). Arvesse lähevad kuriteod, millel on vähemalt
-- üks tulemus.
-- Arvestatakse ainult tulemusi, mis on saadud registreerimise kuul või hiljem.
-- Varasemad tulemused (848 tulemust, 832 kuritegu) on kohtulahendid, mille
-- justiitsministeerium on PNC andmetest kuriteoga ligikaudselt sobitanud ja mis
-- kuuluvad tõenäoliselt sama isiku varasema kohtuasja juurde (README,
-- "Andmekvaliteet", probleem 9). Kõigil neil kuritegudel on ka hilisem tulemus,
-- seega ükski kuritegu välja ei jää.
-- NB: andmete lõpus registreeritud kuritegude pikad menetlused ei ole veel
-- tulemuseni jõudnud, mis vähendab keskmist.
CREATE VIEW reporting.time_to_first_outcome AS
WITH first_outcome AS (
    SELECT c.crime_key, min(o.month) AS first_month, c.month AS crime_month
    FROM core.crime c
    JOIN core.outcome o ON o.crime_id = c.crime_id
    WHERE o.month >= c.month
    GROUP BY c.crime_key, c.month
), valid AS (
    SELECT crime_key,
           ((extract(year FROM first_month) - extract(year FROM crime_month)) * 12
            + extract(month FROM first_month) - extract(month FROM crime_month))::int AS months
    FROM first_outcome
)
SELECT '(kõik)'                                                AS crime_type,
       count(*)                                                AS crimes_with_outcome,
       round(avg(months), 2)                                   AS avg_months,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY months)     AS median_months,
       round(100.0 * count(*) FILTER (WHERE months = 0) / count(*), 1) AS same_month_pct,
       max(months)                                             AS max_months
FROM valid
UNION ALL
SELECT ct.name,
       count(*),
       round(avg(v.months), 2),
       percentile_cont(0.5) WITHIN GROUP (ORDER BY v.months),
       round(100.0 * count(*) FILTER (WHERE v.months = 0) / count(*), 1),
       max(v.months)
FROM valid v
JOIN core.crime_crime_type cct ON cct.crime_key = v.crime_key
JOIN core.crime_type ct        ON ct.crime_type_id = cct.crime_type_id
GROUP BY ct.name;


-- =========================================================================
-- 5. Kui suur osa läbiotsimistest lõpeb vahistamisega, lähtudes läbiotsimise
--    eesmärgist?
-- =========================================================================
-- Eesmärk = 'Object of search'; vahistamine = tulemus 'Suspect arrested'.
CREATE VIEW reporting.search_arrest_rate_by_object AS
SELECT CASE WHEN grouping(so.name) = 1 THEN '(kõik)'
            ELSE coalesce(so.name, '(teadmata)') END                  AS object_of_search,
       count(*)                                                      AS searches,
       count(*) FILTER (WHERE sr.name = 'Suspect arrested')          AS arrests,
       round(100.0 * count(*) FILTER (WHERE sr.name = 'Suspect arrested') / count(*), 2)
                                                                     AS arrest_rate_pct
FROM core.stop_search s
JOIN core.search_outcome sr     ON sr.search_outcome_id = s.search_outcome_id
LEFT JOIN core.search_object so ON so.search_object_id = s.search_object_id
GROUP BY GROUPING SETS ((so.name), ());
