"""Ajastaja: app-konteineri põhiprotsess.

Käivitab impordi (run_import):
  * kohe konteineri käivitumisel, et seisaku ajal saabunud failid ei jääks ootama;
  * seejärel iga kuu ETL_RUN_DAY. päeval kell ETL_RUN_HOUR (UTC), vaikimisi 1. kuupäeval 06:00;
  * demo jaoks iga ETL_INTERVAL_SECONDS sekundi järel, kui see on määratud.

Pärast iga käivitust salvestatakse jooksva kuu impordi aruanne
(data/reports/import_report_YYYY-MM.md).

Kui import ebaõnnestub erindiga (nt andmebaas pole kättesaadav), proovitakse
uuesti ETL_RETRY_SECONDS pärast, mitte alles järgmisel kuul.
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from datetime import datetime, timedelta, timezone

from .config import INTERVAL_SECONDS, RETRY_SECONDS, RUN_DAY, RUN_HOUR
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

    while True:
        try:
            run_import("scheduled")
            # Jooksva kuu aruanne uuendatakse pärast iga käivitust.
            month = datetime.now(timezone.utc).strftime("%Y-%m")
            with connect() as conn:
                log.info("Aruanne: %s", save_report(conn, month))
            when = next_run(datetime.now(timezone.utc))
        except Exception:
            log.exception("Import ebaõnnestus, proovin uuesti %d s pärast", RETRY_SECONDS)
            when = datetime.now(timezone.utc) + timedelta(seconds=RETRY_SECONDS)
        log.info("Järgmine import: %s", when.strftime("%Y-%m-%d %H:%M:%S UTC"))
        while (wait := (when - datetime.now(timezone.utc)).total_seconds()) > 0:
            time.sleep(min(wait, 60))


if __name__ == "__main__":
    main()
