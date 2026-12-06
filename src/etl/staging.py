"""CSV faili laadimine staging-tabelisse koos kirjetaseme kontrollidega.

Fail loetakse ühe korra: iga rida kontrollitakse (row_checks) ja kirjutatakse
COPY abil muutmata kujul staging'usse. Leitud probleemid kirjutatakse
ops.data_issue tabelisse.
"""

from __future__ import annotations

import csv
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

from .datasets import Dataset
from .file_checks import FileCheckError
from .row_checks import CHECKS, REJECTED, Issue, row_month

log = logging.getLogger(__name__)

ISSUE_COLUMNS = ("import_file_id", "source_line_no", "issue_code", "severity",
                 "column_name", "details", "raw_row")


@dataclass
class StageResult:
    rows: int = 0
    rejected: int = 0
    issues: dict[tuple[str, str], int] = field(default_factory=dict)  # (kood, raskus) -> arv
    months: set[str] = field(default_factory=set)
    month_rows: dict[str, int] = field(default_factory=dict)  # kuu -> core'i sobivad read


def load_to_staging(conn: psycopg.Connection, ds: Dataset, path: Path, header: list[str],
                    import_file_id: int) -> StageResult:
    check = CHECKS[ds.name]
    # Faili veergude järjekord võib erineda andmestiku omast.
    order = [header.index(col) for col in ds.source_columns]
    n_cols = len(header)
    result = StageResult()
    issues: list[tuple] = []

    cols = ", ".join(["import_file_id", "source_line_no", *ds.staging_columns])
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE staging.{ds.name}")
        try:
            with path.open(encoding="utf-8-sig", newline="") as fh, \
                    cur.copy(f"COPY staging.{ds.name} ({cols}) FROM STDIN") as copy:
                reader = csv.reader(fh)
                next(reader)  # päis
                for values in reader:
                    line_no = reader.line_num
                    result.rows += 1
                    row_issues: list[Issue] = []
                    if len(values) != n_cols:
                        row_issues.append(Issue(
                            "column_count_mismatch", REJECTED, None,
                            f"Oodati {n_cols} veergu, saadi {len(values)}"))
                        values = (values + [""] * n_cols)[:n_cols]
                    row = dict(zip(header, values))
                    row_issues += check(row)

                    month = row_month(ds.name, row)
                    if month:
                        result.months.add(month)

                    rejected = any(i.severity == REJECTED for i in row_issues)
                    if rejected:
                        result.rejected += 1
                    elif month:
                        result.month_rows[month] = result.month_rows.get(month, 0) + 1
                    for i in row_issues:
                        key = (i.code, i.severity)
                        result.issues[key] = result.issues.get(key, 0) + 1
                        raw = json.dumps(row, ensure_ascii=False) if rejected else None
                        issues.append((import_file_id, line_no, i.code, i.severity,
                                       i.column, i.details, raw))

                    copy.write_row([import_file_id, line_no, *(values[i] for i in order)])
        except UnicodeDecodeError as e:
            raise FileCheckError("encoding_error", f"Fail ei ole UTF-8 kodeeringus: {e}") from e
        except csv.Error as e:
            raise FileCheckError("csv_parse_error", f"CSV viga real {reader.line_num}: {e}") from e

        if issues:
            with cur.copy(f"COPY ops.data_issue ({', '.join(ISSUE_COLUMNS)}) FROM STDIN") as copy:
                for rec in issues:
                    copy.write_row(rec)
        cur.execute(f"ANALYZE staging.{ds.name}")

    log.info("staging.%s: %d rida, tagasi lükatud %d, probleeme %d",
             ds.name, result.rows, result.rejected, len(issues))
    return result
