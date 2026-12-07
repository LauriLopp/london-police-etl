"""Lähte-CSV-de jagamine kuupõhisteks failideks.

Algandmed (data/source/Police_records/) on kolm suurt faili, mis sisaldavad kõiki
kuid korraga. Eeldatavalt avaldab päris allikas (data.police.uk) andmeid kuu kaupa, seega jagame failid kuude kaupa ja simuleerime nii "uute andmete saabumist".

Tulemus (vaikimisi data/upcoming/):
    street_2014-06.csv, outcomes_2014-06.csv, stop_search_2015-03.csv, ...
    overlap/street_2014-07_2014-08.csv ...   (kahe kuu fail, vt --overlap-month)
    manifest.json                            (ridade arv ja MD5 iga faili kohta)

Lõpus kontrollitakse, et:
    * väljundfailide ridade summa == lähtefaili ridade arv;
    * väljundfailide baitide summa (ilma päisteta) == lähtefaili baidid;
    * iga rea kuu vastab failinimes olevale kuule.

Kasutus:
    python scripts/split_demo_data.py
    python scripts/split_demo_data.py --overlap-month 2015-06 --force
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Dataset:
    name: str          # failinime eesliide väljundis
    source_file: str   # lähtefaili nimi
    date_column: str   # veerg, millest kuu tuletatakse ('YYYY-MM' või ISO ajatempel)


DATASETS = [
    Dataset("street", "london-street.csv", "Month"),
    Dataset("outcomes", "london-outcomes.csv", "Month"),
    Dataset("stop_search", "london-stop-and-search.csv", "Date"),
]

INVALID_MONTH = "invalid-month"  # kasutatakse, kui kuud ei õnnestu tuvastada

# Faili puhvri suurus. Vaikimisi 8 KB tähendaks Windowsis (Docker Desktop, projekt
# Windowsi kaustas) iga 8 KB järel eraldi failisüsteemi pöördumist üle VM-i piiri;
# suurem puhver vähendab pöördumisi ~128 korda.
BUFFER_SIZE = 1024 * 1024


@dataclass
class SplitStats:
    rows: dict[str, int] = field(default_factory=dict)
    source_rows: int = 0
    source_bytes: int = 0


def month_of(value: str) -> str:
    """Tagastab 'YYYY-MM' või INVALID_MONTH."""
    v = value.strip()
    if len(v) >= 7 and v[4] == "-" and v[:4].isdigit() and v[5:7].isdigit() and 1 <= int(v[5:7]) <= 12:
        return v[:7]
    return INVALID_MONTH


def next_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y + m // 12}-{m % 12 + 1:02d}"


def parse_line(line: bytes, lineno: int, path: Path) -> list[str]:
    text = line.decode("utf-8")
    if text.count('"') % 2:
        # Mitmerealine väli: reapõhine jagamine ei oleks enam korrektne.
        sys.exit(f"VIGA: {path.name} rida {lineno}: mitmerealine väli, jagamine katkestatud")
    return next(csv.reader([text]))


def split_dataset(ds: Dataset, src_dir: Path, out_dir: Path) -> SplitStats:
    src = src_dir / ds.source_file
    stats = SplitStats(source_bytes=src.stat().st_size)
    handles = {}

    with src.open("rb", buffering=BUFFER_SIZE) as fh:
        header = fh.readline()
        stats.source_bytes -= len(header)
        idx = parse_line(header, 1, src).index(ds.date_column)

        for lineno, line in enumerate(fh, start=2):
            row = parse_line(line, lineno, src)
            month = month_of(row[idx]) if idx < len(row) else INVALID_MONTH
            out = handles.get(month)
            if out is None:
                out = handles[month] = (out_dir / f"{ds.name}_{month}.csv").open("wb", buffering=BUFFER_SIZE)
                out.write(header)
                stats.rows[month] = 0
            out.write(line)
            stats.rows[month] += 1
            stats.source_rows += 1

    for h in handles.values():
        h.close()
    return stats


def write_overlap(ds: Dataset, out_dir: Path, first: str) -> Path | None:
    """Liidab kaks järjestikust kuud üheks failiks (korduva impordi testimiseks)."""
    second = next_month(first)
    parts = [out_dir / f"{ds.name}_{m}.csv" for m in (first, second)]
    if not all(p.exists() for p in parts):
        print(f"  {ds.name}: kuud {first}/{second} puuduvad, kattuvat faili ei tehta")
        return None
    target = out_dir / "overlap" / f"{ds.name}_{first}_{second}.csv"
    target.parent.mkdir(exist_ok=True)
    with target.open("wb", buffering=BUFFER_SIZE) as out:
        for i, p in enumerate(parts):
            with p.open("rb", buffering=BUFFER_SIZE) as fh:
                header = fh.readline()
                if i == 0:
                    out.write(header)
                shutil.copyfileobj(fh, out, BUFFER_SIZE)
    return target


def file_info(path: Path, ds: Dataset) -> dict:
    """Loeb väljundfaili uuesti, kogub kuud ja arvutab MD5."""
    md5 = hashlib.md5()
    months: set[str] = set()
    rows = 0
    with path.open("rb", buffering=BUFFER_SIZE) as fh:
        header = fh.readline()
        md5.update(header)
        idx = parse_line(header, 1, path).index(ds.date_column)
        for lineno, line in enumerate(fh, start=2):
            md5.update(line)
            months.add(month_of(parse_line(line, lineno, path)[idx]))
            rows += 1
    return {"rows": rows, "months": sorted(months), "md5": md5.hexdigest(),
            "bytes": path.stat().st_size, "header_bytes": len(header)}


def verify(ds: Dataset, stats: SplitStats, out_dir: Path) -> dict:
    files = {}
    total_rows = total_bytes = 0
    for month, expected in sorted(stats.rows.items()):
        path = out_dir / f"{ds.name}_{month}.csv"
        info = file_info(path, ds)
        if info["rows"] != expected or info["months"] != [month]:
            sys.exit(f"VIGA: {path.name} kontroll ebaõnnestus: {info}")
        total_rows += info["rows"]
        total_bytes += info["bytes"] - info["header_bytes"]
        files[path.name] = info

    if total_rows != stats.source_rows or total_bytes != stats.source_bytes:
        sys.exit(f"VIGA: {ds.name}: read {total_rows}/{stats.source_rows}, "
                 f"baidid {total_bytes}/{stats.source_bytes}")
    return files


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", type=Path, default=ROOT / "data/source/Police_records")
    p.add_argument("--out", type=Path, default=ROOT / "data/upcoming")
    p.add_argument("--overlap-month", default="auto",
                   help="kattuva faili esimene kuu YYYY-MM (fail sisaldab seda ja järgmist kuud); "
                        "'auto' = iga andmestiku 2. kuu; 'none' = ära tee")
    p.add_argument("--force", action="store_true", help="kustuta olemasolev väljundkaust enne jagamist")
    args = p.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    # .gitkeep hoiab kausta versioonihalduses, seda ei loeta sisuks ega kustutata.
    existing = [p for p in args.out.iterdir() if p.name != ".gitkeep"]
    if existing:
        if not args.force:
            sys.exit(f"VIGA: {args.out} ei ole tühi. Kasuta --force, et see üle kirjutada.")
        for p in existing:
            shutil.rmtree(p) if p.is_dir() else p.unlink()

    manifest: dict = {"source": str(args.source), "datasets": {}}
    for ds in DATASETS:
        print(f"Jagan {ds.source_file} ...")
        stats = split_dataset(ds, args.source, args.out)
        files = verify(ds, stats, args.out)
        entry: dict = {"source_rows": stats.source_rows, "files": files}

        bad = stats.rows.get(INVALID_MONTH, 0)
        months = sorted(m for m in stats.rows if m != INVALID_MONTH)

        if args.overlap_month != "none":
            first = months[1] if args.overlap_month == "auto" and len(months) > 2 else args.overlap_month
            target = write_overlap(ds, args.out, first)
            if target:
                info = file_info(target, ds)
                entry["overlap"] = {target.name: info}
                print(f"  kattuv fail: overlap/{target.name} ({info['rows']} rida)")

        print(f"  OK: {stats.source_rows} rida -> {len(stats.rows)} faili "
              f"({months[0]} .. {months[-1]}), tuvastamata kuuga ridu: {bad}")
        manifest["datasets"][ds.name] = entry

    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Valmis. Manifest: {args.out / 'manifest.json'}")


if __name__ == "__main__":
    main()
