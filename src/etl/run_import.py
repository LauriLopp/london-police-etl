"""Üks impordi käivitus: data/incoming/ -> andmebaas -> processed/ või failed/.

Kasutus (käsitsi; ajastaja kutsub sama funktsiooni välja kord kuus):
    python -m etl.run_import

Sammud:
  1. Kontrollib, et teine import samal ajal ei käi (PostgreSQL advisory lock).
  2. Märgib eelmisest katkenud käivitusest jäänud 'running' failid ebaõnnestunuks.
  3. Leiab incoming/ kaustast CSV failid. Kuritegude failid imporditakse enne
     menetlustulemusi, et tulemuste kuritegu oleks juba olemas.
  4. Impordib iga faili eraldi transaktsioonis (load_file).
  5. Liigutab faili: õnnestunud ja juba imporditud -> processed/, vigane -> failed/.
     Kui andmebaas impordi ajal kaob, jääb fail incoming/ kausta ja imporditakse
     järgmisel käivitusel uuesti.
  6. Kui vähemalt üks fail õnnestus, värskendab dashboardi materialiseeritud
     vaated (dashboard.refresh()).
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

import psycopg

from .config import FAILED_DIR, INCOMING_DIR, MIN_FILE_AGE_SECONDS, PROCESSED_DIR
from .db import connect
from .file_checks import FileCheckError, detect_dataset, read_header
from .load_file import load_file

log = logging.getLogger("etl")

LOCK_ID = 7_310_001  # suvaline, kuid püsiv advisory locki number
DATASET_ORDER = {"street": 0, "outcomes": 1, "stop_search": 2}


def discover(incoming: Path) -> list[Path]:
    """Impordiks valmis CSV failid õiges järjekorras."""
    files = []
    for p in sorted(incoming.iterdir()):
        if p.name.startswith(".") or not p.is_file():
            continue
        if p.suffix.lower() != ".csv":
            log.warning("Jätan vahele (ei ole CSV): %s", p.name)
            continue
        age = time.time() - p.stat().st_mtime
        if age < MIN_FILE_AGE_SECONDS:
            log.info("Jätan järgmisse käivitusse (fail võib alles kopeeruda): %s", p.name)
            continue
        files.append(p)

    def order(p: Path) -> tuple[int, str]:
        try:
            return DATASET_ORDER[detect_dataset(read_header(p)).name], p.name
        except FileCheckError:
            return 9, p.name  # vigane fail: load_file logib põhjuse
    return sorted(files, key=order)


def move(path: Path, target_dir: Path) -> Path:
    """Liigutab faili. Sama nimega fail sihtkaustas jäetakse alles (ajatempel nimes)."""
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / path.name
    if target.exists():
        target = target_dir / f"{path.stem}.{datetime.now():%Y%m%d-%H%M%S}{path.suffix}"
    shutil.move(path, target)
    return target


def _mark_interrupted(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute("""UPDATE ops.import_file SET status = 'failed', finished_at = clock_timestamp(),
                              error_message = 'interrupted: import katkes (nt protsess peatati)'
                       WHERE status = 'running'""")
        cur.execute("""UPDATE ops.import_run SET status = 'failed', finished_at = clock_timestamp(),
                              error_message = 'Käivitus katkes'
                       WHERE status = 'running'""")
        if cur.rowcount:
            log.warning("Eelmine käivitus oli katkenud, märgitud ebaõnnestunuks")
    conn.commit()


def refresh_dashboard(conn: psycopg.Connection) -> None:
    """Värskendab dashboardi vaated. Viga ei muuda impordi tulemust: andmed on
    juba salvestatud, vaated värskendatakse järgmisel õnnestunud käivitusel."""
    started = time.monotonic()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT dashboard.refresh()")
        conn.commit()
        log.info("Dashboardi vaated värskendatud (%.0f s)", time.monotonic() - started)
    except psycopg.Error as e:
        conn.rollback()
        log.warning("Dashboardi vaadete värskendamine ebaõnnestus: %s", str(e).strip())


def run_import(trigger: str = "manual") -> str:
    """Käivitab impordi. Tagastab käivituse staatuse."""
    for d in (INCOMING_DIR, PROCESSED_DIR, FAILED_DIR):
        d.mkdir(parents=True, exist_ok=True)

    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_ID,))
            if not cur.fetchone()[0]:
                log.warning("Teine import juba käib, jätan selle käivituse vahele")
                return "locked"
        conn.commit()
        try:
            _mark_interrupted(conn)
            with conn.cursor() as cur:
                cur.execute("INSERT INTO ops.import_run (trigger) VALUES (%s) RETURNING import_run_id",
                            (trigger,))
                run_id = cur.fetchone()[0]
            conn.commit()

            files = discover(INCOMING_DIR)
            log.info("Käivitus %d (%s): leitud %d uut faili", run_id, trigger, len(files))
            counts = {"success": 0, "failed": 0, "skipped": 0}
            for path in files:
                status = load_file(conn, path, run_id=run_id)
                counts[status] += 1
                target = move(path, FAILED_DIR if status == "failed" else PROCESSED_DIR)
                log.info("  -> %s", target.relative_to(target.parents[1]))

            if counts["failed"] == 0:
                run_status = "success"
            elif counts["success"] + counts["skipped"] > 0:
                run_status = "partial"
            else:
                run_status = "failed"
            with conn.cursor() as cur:
                cur.execute(
                    """UPDATE ops.import_run
                       SET status = %s, finished_at = clock_timestamp(), files_found = %s,
                           files_success = %s, files_failed = %s, files_skipped = %s
                       WHERE import_run_id = %s""",
                    (run_status, len(files), counts["success"], counts["failed"],
                     counts["skipped"], run_id))
            conn.commit()
            log.info("Käivitus %d lõppes: %s (õnnestus %d, ebaõnnestus %d, vahele jäeti %d)",
                     run_id, run_status, counts["success"], counts["failed"], counts["skipped"])
            if counts["success"]:
                refresh_dashboard(conn)
            return run_status
        finally:
            if not conn.closed:
                conn.rollback()
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
                conn.commit()


def main() -> None:
    argparse.ArgumentParser(description=__doc__,
                            formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")
    status = run_import("manual")
    sys.exit(0 if status in ("success", "locked") else 1)


if __name__ == "__main__":
    main()
