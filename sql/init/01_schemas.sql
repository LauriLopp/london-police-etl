-- Andmebaasi kihid (vt README "Andmebaasi kihid")
CREATE SCHEMA IF NOT EXISTS staging;    -- toorandmed CSV-st, kõik veerud tekstina
CREATE SCHEMA IF NOT EXISTS core;       -- puhastatud, tüübitud ja võtmetega tabelid
CREATE SCHEMA IF NOT EXISTS reporting;  -- analüüsivaated
CREATE SCHEMA IF NOT EXISTS ops;        -- impordi logi, tagasilükatud read, kvaliteediprobleemid
