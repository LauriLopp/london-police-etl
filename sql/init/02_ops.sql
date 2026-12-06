-- Impordi logi ja andmekvaliteedi probleemid.
-- Igakuine aruandlus tehakse nende tabelite põhjal.

-- Iga impordi käivitus (ajastatud või käsitsi). Ka käivitus, mis uusi faile
-- ei leidnud, salvestatakse: nii on näha, et kontroll toimus.
CREATE TABLE ops.import_run (
    import_run_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trigger         text        NOT NULL CHECK (trigger IN ('scheduled', 'manual')),
    status          text        NOT NULL DEFAULT 'running'
                                CHECK (status IN ('running', 'success', 'partial', 'failed')),
    started_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at     timestamptz,
    files_found     integer,
    files_success   integer,
    files_failed    integer,
    files_skipped   integer,
    error_message   text
);

-- Iga imporditud (või importida proovitud) fail.
CREATE TABLE ops.import_file (
    import_file_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    import_run_id   bigint REFERENCES ops.import_run,   -- NULL = imporditud otse käsurealt
    file_name       text        NOT NULL,
    file_md5        text        NOT NULL,
    file_bytes      bigint      NOT NULL,
    dataset         text        CHECK (dataset IN ('street', 'outcomes', 'stop_search')),
    status          text        NOT NULL DEFAULT 'running'
                                CHECK (status IN ('running', 'success', 'failed', 'skipped')),
    started_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at     timestamptz,
    rows_in_file    integer,                 -- andmeread (ilma päiseta)
    rows_rejected   integer,                 -- kirjetaseme kontrollis tagasi lükatud
    months          text[],                  -- failis olevad kuud, nt {2014-06,2014-07}
    stats           jsonb,                   -- transformi sammude kaupa lisatud/muudetud read
    error_message   text                     -- failitaseme viga või erind
);

-- Sama sisuga faili ei impordita kaks korda.
CREATE UNIQUE INDEX import_file_md5_success_uq
    ON ops.import_file (file_md5) WHERE status = 'success';

-- Kvaliteediprobleemid nii kirje (source_line_no olemas) kui ka faili tasandil.
--   rejected: rida ei jõua core'i
--   warning:  rida jõuab core'i, kuid probleem vajab tähelepanu
--   info:     teadaolev omadus (nt duplikaat, mis eemaldati)
CREATE TABLE ops.data_issue (
    data_issue_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    import_file_id  bigint      NOT NULL REFERENCES ops.import_file ON DELETE CASCADE,
    source_line_no  integer,                 -- NULL = faili või grupi tasandi probleem
    issue_code      text        NOT NULL,
    severity        text        NOT NULL CHECK (severity IN ('rejected', 'warning', 'info')),
    column_name     text,
    details         text,
    raw_row         jsonb,                   -- tagasi lükatud rea algväärtused
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX data_issue_file_idx ON ops.data_issue (import_file_id, issue_code);
-- Transform jätab tagasi lükatud read selle indeksi abil vahele.
CREATE INDEX data_issue_rejected_idx ON ops.data_issue (import_file_id, source_line_no)
    WHERE severity = 'rejected';
