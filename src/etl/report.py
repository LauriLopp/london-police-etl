"""Igakuine impordi aruanne (Markdown) reporting skeemi vaadete põhjal.

Kasutus:
    python -m etl.report                  # jooksev kuu, väljund ekraanile
    python -m etl.report 2026-12          # valitud kuu
    python -m etl.report 2026-12 --save   # salvesta data/reports/import_report_2026-12.md

Ajastaja salvestab jooksva kuu aruande pärast iga käivitust.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from .config import REPORTS_DIR
from .db import connect

SEVERITY_ET = {"rejected": "tagasi lükatud", "warning": "hoiatus", "info": "info"}
STATUS_ET = {"success": "õnnestus", "failed": "ebaõnnestus", "skipped": "vahele jäetud",
             "running": "pooleli"}


def _n(v) -> str:
    """Arv tuhandeliste eraldajaga (1 234 567)."""
    return "-" if v is None else f"{int(v):,}".replace(",", " ")


def _months(months: list[str] | None) -> str:
    if not months:
        return "-"
    if len(months) <= 3:
        return ", ".join(months)
    return f"{months[0]} … {months[-1]} ({len(months)} kuud)"


def _table(headers: list[str], rows: list[list], align: str | None = None) -> str:
    align = align or "l" * len(headers)
    sep = ["---:" if a == "r" else "---" for a in align]
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(sep) + " |"]
    for r in rows:
        lines.append("| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |")
    return "\n".join(lines)


def build_report(conn: psycopg.Connection, month: str) -> str:
    first_day = date.fromisoformat(f"{month}-01")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM reporting.import_monthly_summary WHERE import_month = %s",
                    (first_day,))
        s = cur.fetchone()
        cur.execute("""SELECT * FROM reporting.import_file_summary WHERE import_month = %s
                       ORDER BY started_at""", (first_day,))
        files = cur.fetchall()
        cur.execute("""SELECT * FROM reporting.import_issue_summary WHERE import_month = %s
                       ORDER BY array_position(ARRAY['rejected','warning','info'], severity),
                                issues DESC""", (first_day,))
        issues = cur.fetchall()
        cur.execute("""SELECT * FROM reporting.import_errors WHERE import_month = %s
                       ORDER BY started_at""", (first_day,))
        errors = cur.fetchall()
        cur.execute("SELECT * FROM reporting.data_quality_summary")
        dq = cur.fetchall()

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    out = [f"# Impordi aruanne: {month}", "", f"Koostatud {now}.", ""]

    out += ["## Kokkuvõte", ""]
    if not s:
        out += ["Sel kuul impordi käivitusi ei olnud.", ""]
    else:
        status = "vigadeta" if s["files_failed"] == 0 and s["runs_with_errors"] == 0 else "esines vigu"
        out += [_table(["Näitaja", "Väärtus"], [
            ["Impordi käivitusi", f"{s['runs']} (neist uute failideta {s['runs_without_new_files']})"],
            ["Viimane käivitus", s["last_run_at"].strftime("%Y-%m-%d %H:%M") if s["last_run_at"] else "-"],
            ["Faile kokku", s["files"]],
            ["… õnnestus / ebaõnnestus / vahele jäeti",
             f"{s['files_success']} / {s['files_failed']} / {s['files_skipped']}"],
            ["Imporditud andmete kuud", _months(s["data_months"])],
            ["Ridu failides", _n(s["rows_in_files"])],
            ["Lisatud core'i", _n(s["rows_added"])],
            ["… neist asendasid sama kuu varasemaid ridu", _n(s["rows_replaced"])],
            ["Tagasi lükatud ridu", _n(s["rows_rejected"])],
            ["Hoiatusi", _n(s["warnings"])],
            ["Tulemus", status],
        ]), ""]

    out += ["## Failid", ""]
    if files:
        out += [_table(
            ["Fail", "Andmestik", "Staatus", "Andmete kuud", "Ridu", "Lisatud", "Asendatud",
             "Vahele jäetud", "Tagasi lükatud", "Hoiatusi", "Kestus, s"],
            [[f["file_name"], f["dataset"] or "-", STATUS_ET.get(f["status"], f["status"]),
              _months(f["data_months"]), _n(f["rows_in_file"]), _n(f["rows_added"]),
              _n(f["rows_replaced"]), _n(f["rows_skipped"]), _n(f["rows_rejected"]), _n(f["warnings"]),
              "-" if f["duration_s"] is None else f["duration_s"]] for f in files],
            "llllrrrrrrr"), "",
            "*Lisatud* = kuriteod, menetlustulemused või läbiotsimised core'is. "
            "*Asendatud* = samade kuude varasemad read, mis asendati (korduv import või "
            "parandatud andmed). *Vahele jäetud* = failis korduvad või ühendatud read "
            "(täpsed duplikaadid, sama Crime ID mitu rida).", ""]
    else:
        out += ["Faile ei imporditud.", ""]

    out += ["## Andmekvaliteedi probleemid", ""]
    if issues:
        out += [_table(["Andmestik", "Raskusaste", "Kood", "Arv", "Faile", "Näide"],
                       [[i["dataset"] or "-", SEVERITY_ET[i["severity"]], i["issue_code"],
                         _n(i["issues"]), i["files"], (i["example"] or "")[:90]] for i in issues],
                       "lllrrl"), "",
                "Üksikasjad koos rea numbritega: `ops.data_issue`.", ""]
    else:
        out += ["Probleeme ei leitud.", ""]

    out += ["## Vead", ""]
    if errors:
        out += [_table(["Aeg", "Tase", "Fail", "Viga"],
                       [[e["started_at"].strftime("%Y-%m-%d %H:%M"), e["level"],
                         e["file_name"] or "-", (e["error_message"] or "")[:120]] for e in errors]), ""]
    else:
        out += ["Vigu ei esinenud.", ""]

    out += ["## Andmete seis andmebaasis", "",
            "Andmestike vahelised kontrollid kõigil core'i andmetel (mitte ainult selle kuu impordil).", "",
            _table(["Kontroll", "Kirjeldus", "Ridu"],
                   [[d["check_code"], d["description"], _n(d["rows"])] for d in dq], "llr"), ""]
    return "\n".join(out)


def save_report(conn: psycopg.Connection, month: str) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"import_report_{month}.md"
    path.write_text(build_report(conn, month), encoding="utf-8")
    return path


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("month", nargs="?", default=datetime.now(timezone.utc).strftime("%Y-%m"),
                   help="impordikuu YYYY-MM (vaikimisi jooksev kuu)")
    p.add_argument("--save", action="store_true", help=f"salvesta faili kausta {REPORTS_DIR}")
    args = p.parse_args()
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", args.month):
        p.error("kuu peab olema kujul YYYY-MM")

    with connect() as conn:
        if args.save:
            print(f"Salvestatud: {save_report(conn, args.month)}")
        else:
            sys.stdout.write(build_report(conn, args.month) + "\n")


if __name__ == "__main__":
    main()
