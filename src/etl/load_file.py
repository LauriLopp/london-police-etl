"""Ühe või mitme CSV faili import: failikontroll -> staging -> core.

Kasutus:
    python -m etl.load_file data/incoming/street_2014-06.csv [...]
    python -m etl.load_file --stage-only data/incoming/street_2014-06.csv

Iga fail imporditakse ühes transaktsioonis: vea korral ei jää core'i poolikuid
andmeid. Faili kirje (ops.import_file) ja failitaseme viga salvestatakse eraldi
transaktsioonis, et need säiliksid ka tagasipööramise korral.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from .config import MAX_REJECTED_SHARE
from .db import connect
from .file_checks import FileCheckError, detect_dataset, inspect_file, read_header
from .staging import StageResult, load_to_staging
from .transform import run_transform

log = logging.getLogger("etl")


def _register(conn: psycopg.Connection, path: Path, md5: str, size: int,
              run_id: int | None) -> tuple[int, bool]:
    """Lisab faili kirje. Tagastab (import_file_id, kas_juba_imporditud)."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM ops.import_file WHERE file_md5 = %s AND status = 'success'",
                    (md5,))
        already = cur.fetchone() is not None
        cur.execute(
            """INSERT INTO ops.import_file (import_run_id, file_name, file_md5, file_bytes, status,
                                            finished_at, error_message)
               VALUES (%s, %s, %s, %s, %s, CASE WHEN %s THEN clock_timestamp() END, %s)
               RETURNING import_file_id""",
            (run_id, path.name, md5, size, "skipped" if already else "running", already,
             "Sama sisuga fail on juba imporditud" if already else None),
        )
        file_id = cur.fetchone()[0]
    conn.commit()
    return file_id, already


def _fail(conn: psycopg.Connection, file_id: int, code: str, message: str,
          result: StageResult | None = None) -> None:
    """Pöörab faili muudatused tagasi ja salvestab vea.

    Kirjetaseme probleemid kaovad koos tagasipööramisega, seega salvestatakse
    nende kokkuvõte (kood ja arv) import_file.stats veergu.
    """
    conn.rollback()
    summary = None
    if result is not None:
        summary = {"row_issues": {f"{c}/{s}": n for (c, s), n in sorted(result.issues.items())}}
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE ops.import_file
               SET status = 'failed', finished_at = clock_timestamp(), error_message = %s,
                   rows_in_file = %s, rows_rejected = %s, stats = %s
               WHERE import_file_id = %s""",
            (f"{code}: {message}", result.rows if result else None,
             result.rejected if result else None, Jsonb(summary) if summary else None, file_id),
        )
        cur.execute(
            """INSERT INTO ops.data_issue (import_file_id, issue_code, severity, details)
               VALUES (%s, %s, 'rejected', %s)""",
            (file_id, code, message),
        )
    conn.commit()


def load_file(conn: psycopg.Connection, path: Path, stage_only: bool = False,
              run_id: int | None = None) -> str:
    """Impordib ühe faili. Tagastab lõppstaatuse (success / failed / skipped)."""
    log.info("Fail %s", path)
    try:
        info = inspect_file(path)
    except FileCheckError as e:
        # Faili ei saa isegi lugeda: kirje ilma räsita ei oleks kasulik.
        log.error("  VIGA %s: %s", e.code, e.message)
        return "failed"

    file_id, already = _register(conn, path, info.md5, info.size, run_id)
    if already:
        log.info("  vahele jäetud: sama sisuga fail on juba imporditud")
        return "skipped"

    result = None
    try:
        if info.size == 0:
            raise FileCheckError("empty_file", "Fail on tühi (0 baiti)")
        header = read_header(path)
        ds = detect_dataset(header)
        log.info("  andmestik: %s", ds.name)

        result = load_to_staging(conn, ds, path, header, file_id)
        if info.has_bom:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO ops.data_issue (import_file_id, issue_code, severity, details)
                               VALUES (%s, 'utf8_bom', 'info', 'Fail algab UTF-8 BOM märgiga')""",
                            (file_id,))
        if result.rows == 0:
            raise FileCheckError("no_data_rows", "Failis on ainult päis")
        share = result.rejected / result.rows
        if share > MAX_REJECTED_SHARE:
            raise FileCheckError(
                "too_many_rejected_rows",
                f"Tagasi lükati {result.rejected}/{result.rows} rida ({share:.1%}), "
                f"lubatud kuni {MAX_REJECTED_SHARE:.0%}. Fail on tõenäoliselt vigane.")

        stats = {} if stage_only else run_transform(conn, ds)

        with conn.cursor() as cur:
            cur.execute(
                """UPDATE ops.import_file
                   SET dataset = %s, status = %s, finished_at = clock_timestamp(), rows_in_file = %s,
                       rows_rejected = %s, months = %s, stats = %s, error_message = %s
                   WHERE import_file_id = %s""",
                (ds.name, "skipped" if stage_only else "success", result.rows, result.rejected,
                 sorted(result.months), Jsonb(stats),
                 "Ainult staging (--stage-only)" if stage_only else None, file_id),
            )
        conn.commit()
    except FileCheckError as e:
        log.error("  VIGA %s: %s", e.code, e.message)
        _fail(conn, file_id, e.code, e.message, result)
        return "failed"
    except Exception as e:
        log.exception("  ootamatu viga")
        _fail(conn, file_id, "unexpected_error", f"{type(e).__name__}: {e}", result)
        return "failed"

    log.info("  OK: %d rida, tagasi lükatud %d, kuud %s",
             result.rows, result.rejected, ", ".join(sorted(result.months)))
    return "skipped" if stage_only else "success"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--stage-only", action="store_true",
                   help="laadi ainult staging'usse (arenduseks); core'i ei muudeta")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")

    with connect() as conn:
        statuses = [load_file(conn, f, args.stage_only) for f in args.files]
    failed = statuses.count("failed")
    log.info("Kokku: %d faili, ebaõnnestus %d", len(statuses), failed)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
