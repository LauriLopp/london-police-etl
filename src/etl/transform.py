"""Staging -> core transform.

Iga andmestiku transform on failis sql/transform/<andmestik>.sql. Fail on jagatud
sammudeks kommentaariga `-- step: <nimi>`; iga samm käivitatakse eraldi, et
logida, mitu rida see lisas või muutis.
"""

from __future__ import annotations

import logging
import re
import time

import psycopg

from .config import SQL_DIR
from .datasets import Dataset

log = logging.getLogger(__name__)

STEP_RE = re.compile(r"^-- step: (\S+)\s*$", re.MULTILINE)


def load_steps(ds: Dataset) -> list[tuple[str, str]]:
    sql = (SQL_DIR / "transform" / f"{ds.name}.sql").read_text(encoding="utf-8")
    parts = STEP_RE.split(sql)
    # parts = [sissejuhatus, nimi1, sql1, nimi2, sql2, ...]
    return [(parts[i], parts[i + 1].strip()) for i in range(1, len(parts), 2)]


def run_transform(conn: psycopg.Connection, ds: Dataset) -> dict[str, int]:
    """Käivitab transformi jooksvas transaktsioonis. Tagastab rea arvu sammu kohta."""
    stats: dict[str, int] = {}
    with conn.cursor() as cur:
        for name, sql in load_steps(ds):
            t0 = time.monotonic()
            cur.execute(sql)
            stats[name] = cur.rowcount
            log.info("  %-32s %9d rida  %5.1f s", name, cur.rowcount, time.monotonic() - t0)
    return stats
