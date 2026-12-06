"""Failitaseme kontrollid: fail on olemas ja loetav, päis tunnustatud andmestik.

Kontrollid, mis vajavad kogu faili läbilugemist (kodeering, andmeridade olemasolu,
tagasi lükatud ridade osakaal), tehakse laadimise ajal moodulis staging.py.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path

from .datasets import DATASETS, Dataset

UTF8_BOM = b"\xef\xbb\xbf"


class FileCheckError(Exception):
    """Fail ei sobi importimiseks. `code` salvestatakse ops.data_issue tabelisse."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class FileInfo:
    path: Path
    md5: str
    size: int
    has_bom: bool


def inspect_file(path: Path) -> FileInfo:
    if not path.is_file():
        raise FileCheckError("file_not_found", f"Faili ei leitud: {path}")
    md5 = hashlib.md5()
    with path.open("rb") as fh:
        first = fh.read(1 << 20)
        has_bom = first.startswith(UTF8_BOM)
        while first:
            md5.update(first)
            first = fh.read(1 << 20)
    size = path.stat().st_size
    return FileInfo(path=path, md5=md5.hexdigest(), size=size, has_bom=has_bom)


def read_header(path: Path) -> list[str]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            header = next(csv.reader(fh), None)
    except UnicodeDecodeError as e:
        raise FileCheckError("encoding_error", f"Fail ei ole UTF-8 kodeeringus: {e}") from e
    if not header or not any(h.strip() for h in header):
        raise FileCheckError("missing_header", "Failil puudub päis")
    return [h.strip() for h in header]


def detect_dataset(header: list[str]) -> Dataset:
    """Andmestik tuvastatakse päise, mitte failinime järgi.

    Veergude järjekord võib erineda, kuid veergude hulk peab täpselt ühtima:
    puuduv veerg tähendaks andmete kadu ja lisaveerg muutunud lähteformaati.
    """
    dupes = sorted({h for h in header if header.count(h) > 1})
    if dupes:
        raise FileCheckError("duplicate_columns", f"Korduvad veerud päises: {dupes}")

    got = set(header)
    best, best_overlap = None, 0
    for ds in DATASETS:
        expected = set(ds.source_columns)
        if got == expected:
            return ds
        overlap = len(got & expected)
        if overlap > best_overlap:
            best, best_overlap = ds, overlap

    if best is None or best_overlap == 0:
        raise FileCheckError("unknown_header", f"Päis ei vasta ühelegi andmestikule: {header}")
    expected = set(best.source_columns)
    raise FileCheckError(
        "header_mismatch",
        f"Päis sarnaneb andmestikuga '{best.name}', kuid "
        f"puuduvad veerud: {sorted(expected - got)}, lisaveerud: {sorted(got - expected)}",
    )
