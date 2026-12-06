-- Core: puhastatud ja tüübitud relatsiooniline mudel (vt docs/database.md).
-- Sisaldab ainult lähteandmeid ja neist üheselt tuletatud väärtusi.

-- === Klassifikaatorid ======================================================

CREATE TABLE core.police_force (
    police_force_id     smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                text NOT NULL UNIQUE
);

CREATE TABLE core.crime_type (
    crime_type_id       smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                text NOT NULL UNIQUE
);

-- Ühine kuritegude viimasele tulemusele ja menetlustulemustele.
CREATE TABLE core.outcome_category (
    outcome_category_id smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                text NOT NULL UNIQUE
);

CREATE TABLE core.search_object (
    search_object_id    smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                text NOT NULL UNIQUE
);

CREATE TABLE core.search_outcome (
    search_outcome_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                text NOT NULL UNIQUE
);

-- === Asukoht: omavalitsus -> LSOA -> punkt =================================

CREATE TABLE core.local_authority (
    local_authority_id  smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name                text NOT NULL UNIQUE          -- Londonis linnaosa (borough)
);

CREATE TABLE core.lsoa (
    lsoa_code           char(9) PRIMARY KEY CHECK (lsoa_code ~ '^[EW]01[0-9]{6}$'),
    lsoa_name           text NOT NULL,
    local_authority_id  smallint NOT NULL REFERENCES core.local_authority
);
CREATE INDEX lsoa_local_authority_idx ON core.lsoa (local_authority_id);

-- Anonüümitud punkt. Sama punkti juurde kuulub alati sama tänavanimi ja LSOA.
-- Läbiotsimiste punktidel nimi ja LSOA puuduvad, kui punkti pole kuritegude andmetes.
CREATE TABLE core.location (
    location_id         integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    latitude            numeric(9,6) NOT NULL CHECK (latitude  BETWEEN 49 AND 61),
    longitude           numeric(9,6) NOT NULL CHECK (longitude BETWEEN -9 AND 2.5),
    location_name       text,
    lsoa_code           char(9) REFERENCES core.lsoa,
    UNIQUE (latitude, longitude)
);
CREATE INDEX location_lsoa_idx ON core.location (lsoa_code);

-- === Kuriteod ==============================================================

-- Identifikaatoriga kuritegu: võti on crime_id.
-- Identifikaatorita (antisotsiaalne käitumine): võti on (row_hash, occurrence_no).
--   row_hash      = lähterea kõigi väärtuste MD5;
--   occurrence_no = identsete ridade järjekorranumber failis (1, 2, ...).
-- Nii annab sama kuu korduv import samad võtmed ega tekita duplikaate.
CREATE TABLE core.crime (
    crime_key                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    crime_id                    text UNIQUE CHECK (crime_id ~ '^[0-9a-f]{64}$'),
    month                       date NOT NULL CHECK (month = date_trunc('month', month)),
    reported_by_force_id        smallint NOT NULL REFERENCES core.police_force,
    falls_within_force_id       smallint NOT NULL REFERENCES core.police_force,
    last_outcome_category_id    smallint REFERENCES core.outcome_category,
    location_id                 integer REFERENCES core.location,
    row_hash                    text,
    occurrence_no               integer,
    import_file_id              bigint NOT NULL REFERENCES ops.import_file,
    UNIQUE (row_hash, occurrence_no),
    CHECK ((crime_id IS NOT NULL AND row_hash IS NULL AND occurrence_no IS NULL)
        OR (crime_id IS NULL AND row_hash IS NOT NULL AND occurrence_no IS NOT NULL))
);
CREATE INDEX crime_month_idx ON core.crime (month);
CREATE INDEX crime_location_idx ON core.crime (location_id);

-- Ühel kuriteol võib olla mitu liiki (nt poevargus + vägivald samas juhtumis).
CREATE TABLE core.crime_crime_type (
    crime_key       bigint   NOT NULL REFERENCES core.crime ON DELETE CASCADE,
    crime_type_id   smallint NOT NULL REFERENCES core.crime_type,
    PRIMARY KEY (crime_key, crime_type_id)
);
CREATE INDEX crime_crime_type_type_idx ON core.crime_crime_type (crime_type_id);

-- Menetlustulemus: "kuus M sai kuritegu X tulemuse Y".
-- Välisvõtit core.crime tabelile ei ole: osa tulemusi kuulub kuritegudele,
-- mis registreeriti enne andmete algust (vt docs/database.md).
CREATE TABLE core.outcome (
    crime_id                text     NOT NULL CHECK (crime_id ~ '^[0-9a-f]{64}$'),
    month                   date     NOT NULL CHECK (month = date_trunc('month', month)),
    outcome_category_id     smallint NOT NULL REFERENCES core.outcome_category,
    reported_by_force_id    smallint NOT NULL REFERENCES core.police_force,
    falls_within_force_id   smallint NOT NULL REFERENCES core.police_force,
    import_file_id          bigint   NOT NULL REFERENCES ops.import_file,
    PRIMARY KEY (crime_id, month, outcome_category_id)
);
CREATE INDEX outcome_category_idx ON core.outcome (outcome_category_id);

-- === Läbiotsimised =========================================================

CREATE TABLE core.stop_search (
    stop_search_key             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    searched_at                 timestamptz NOT NULL,
    search_type                 text NOT NULL,
    part_of_policing_operation  boolean,
    location_id                 integer REFERENCES core.location,
    gender                      text,
    age_range                   text,
    self_defined_ethnicity      text,
    officer_defined_ethnicity   text,
    legislation                 text,
    search_object_id            smallint REFERENCES core.search_object,
    search_outcome_id           smallint NOT NULL REFERENCES core.search_outcome,
    outcome_linked_to_object    boolean,
    removal_of_outer_clothing   boolean,
    row_hash                    text    NOT NULL,
    occurrence_no               integer NOT NULL,
    import_file_id              bigint  NOT NULL REFERENCES ops.import_file,
    UNIQUE (row_hash, occurrence_no)
);
CREATE INDEX stop_search_searched_at_idx ON core.stop_search (searched_at);
CREATE INDEX stop_search_object_idx ON core.stop_search (search_object_id);

-- === Abifunktsioon =========================================================

-- Kas tänavanimi on kirjutatud suurtähtedega ('On or near STONE BUILDINGS')?
-- Sama punkti kohta eelistatakse tavalise kirjapildiga nime.
CREATE FUNCTION core.is_all_caps_location(name text) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
    SELECT regexp_replace(name, '^On or near ', '') = upper(regexp_replace(name, '^On or near ', ''))
$$;
