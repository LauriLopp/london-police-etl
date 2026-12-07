"""Ajastaja: app-konteineri põhiprotsess.

Käivitab impordi (run_import):
  * kohe konteineri käivitumisel, et seisaku ajal saabunud failid ei jääks ootama;
  * seejärel iga kuu ETL_RUN_DAY. päeval kell ETL_RUN_HOUR (UTC), vaikimisi 1. kuupäeval 06:00;
  * demo jaoks iga ETL_INTERVAL_SECONDS sekundi järel, kui see on määratud.

Pärast iga käivitust salvestatakse jooksva kuu impordi aruanne
(data/reports/import_report_YYYY-MM.md).

Kui import ebaõnnestub erindiga (nt andmebaas pole kättesaadav), proovitakse
uuesti kuni ETL_MAX_RETRIES korda järjest. Ooteaeg kahekordistub iga katsega
(exponential backoff): vaikimisi 5, 10, 20, 40, 80 minutit. Kui ka need
ebaõnnestuvad, oodatakse järgmist ajastatud käivitust.
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from datetime import datetime, timedelta, timezone

from .config import INTERVAL_SECONDS, MAX_RETRIES, RETRY_SECONDS, RUN_DAY, RUN_HOUR
from .db import connect
from .report import save_report
from .run_import import run_import

log = logging.getLogger("etl")


def next_monthly_run(now: datetime, day: int = RUN_DAY, hour: int = RUN_HOUR) -> datetime:
    """Järgmine ajastatud aeg pärast `now`."""
    candidate = now.replace(day=day, hour=hour, minute=0, second=0, microsecond=0)
    if candidate <= now:
        year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
        candidate = candidate.replace(year=year, month=month)
    return candidate


def next_run(now: datetime) -> datetime:
    if INTERVAL_SECONDS:
        return now + timedelta(seconds=INTERVAL_SECONDS)
    return next_monthly_run(now)


def after_failure(now: datetime, failures: int, max_retries: int = MAX_RETRIES,
                  retry_seconds: int = RETRY_SECONDS) -> datetime:
    """Järgmine katse pärast `failures`. järjestikust ebaõnnestumist.

    Ooteaeg kahekordistub iga katsega (retry_seconds, 2x, 4x, ...), et lühike
    katkestus saaks kiiresti lahenduse ja pikem kataks vähemate katsetega.
    Kui kordused on otsas, on järgmine katse ajastatud ajal."""
    if failures <= max_retries:
        return now + timedelta(seconds=retry_seconds * 2 ** (failures - 1))
    return next_run(now)


def _stop(signum, _frame):
    log.info("Ajastaja peatatakse (signaal %d)", signum)
    sys.exit(0)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S")
    # Konteineris on see protsess PID 1, mis ilma käsitlejata ignoreerib SIGTERM-i.
    signal.signal(signal.SIGTERM, _stop)
    if INTERVAL_SECONDS:
        log.info("Ajastaja käivitus: import iga %d sekundi järel (demo režiim)", INTERVAL_SECONDS)
    else:
        log.info("Ajastaja käivitus: import iga kuu %d. päeval kell %02d:00 UTC", RUN_DAY, RUN_HOUR)

    failures = 0
    while True:
        try:
            run_import("scheduled")
            # Jooksva kuu aruanne uuendatakse pärast iga käivitust.
            month = datetime.now(timezone.utc).strftime("%Y-%m")
            with connect() as conn:
                log.info("Aruanne: %s", save_report(conn, month))
            failures = 0
            when = next_run(datetime.now(timezone.utc))
        except Exception:
            failures += 1
            now = datetime.now(timezone.utc)
            when = after_failure(now, failures)
            if failures <= MAX_RETRIES:
                log.exception("Import ebaõnnestus (katse %d/%d), proovin uuesti %d min pärast",
                              failures, MAX_RETRIES + 1, (when - now).total_seconds() // 60)
            else:
                log.exception("Import ebaõnnestus %d korda järjest, loobun kuni järgmise "
                              "ajastatud käivituseni", failures)
                failures = 0
        log.info("Järgmine import: %s", when.strftime("%Y-%m-%d %H:%M:%S UTC"))
        while (wait := (when - datetime.now(timezone.utc)).total_seconds()) > 0:
            time.sleep(min(wait, 60))


if __name__ == "__main__":
    main()
