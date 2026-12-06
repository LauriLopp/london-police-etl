-- Staging: CSV read muutmata kujul, kõik veerud tekstina.
-- Tabel tühjendatakse iga faili impordi alguses, seega sisaldab see korraga
-- ainult ühe faili ridu. Tühi CSV väli salvestatakse tühja stringina ('').

CREATE TABLE staging.street (
    import_file_id          bigint  NOT NULL,
    source_line_no          integer NOT NULL,   -- rea number failis (päis = 1)
    crime_id                text,
    month                   text,
    reported_by             text,
    falls_within            text,
    longitude               text,
    latitude                text,
    location                text,
    lsoa_code               text,
    lsoa_name               text,
    crime_type              text,
    last_outcome_category   text,
    context                 text
);

CREATE TABLE staging.outcomes (
    import_file_id          bigint  NOT NULL,
    source_line_no          integer NOT NULL,
    crime_id                text,
    month                   text,
    reported_by             text,
    falls_within            text,
    longitude               text,
    latitude                text,
    location                text,
    lsoa_code               text,
    lsoa_name               text,
    outcome_type            text
);

CREATE TABLE staging.stop_search (
    import_file_id                              bigint  NOT NULL,
    source_line_no                              integer NOT NULL,
    type                                        text,
    date                                        text,
    part_of_a_policing_operation                text,
    policing_operation                          text,
    latitude                                    text,
    longitude                                   text,
    gender                                      text,
    age_range                                   text,
    self_defined_ethnicity                      text,
    officer_defined_ethnicity                   text,
    legislation                                 text,
    object_of_search                            text,
    outcome                                     text,
    outcome_linked_to_object_of_search          text,
    removal_of_more_than_just_outer_clothing    text
);
