"""Uute andmete "saabumise" simuleerimine: kopeerib kuu failid upcoming/ -> incoming/.

Päris allikas avaldab andmed kuu kaupa. See skript teeb sama: valitud kuu(de)
failid (street, outcomes, stop_search) kopeeritakse importija sihtkausta.
Faile kopeeritakse, mitte ei tõsteta, et sama kuud saaks hiljem uuesti
"saata" (korduva impordi test).

Kasutus:
    python scripts/release_month.py 2014-06              # üks kuu
    python scripts/release_month.py 2014-06 2014-09      # kuud vahemikus (k.a)
    python scripts/release_month.py --overlap            # kattuvate kuude testfailid
    python scripts/release_month.py --all                # kõik kuud
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPCOMING = ROOT / "data/upcoming"
INCOMING = ROOT / "data/incoming"
MONTH_FILE = re.compile(r"^(street|outcomes|stop_search)_(\d{4}-\d{2})\.csv$")


def months_between(first: str, last: str) -> list[str]:
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while f"{y}-{m:02d}" <= last:
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("first", nargs="?", help="kuu YYYY-MM")
    p.add_argument("last", nargs="?", help="viimane kuu YYYY-MM (vahemiku korral)")
    p.add_argument("--overlap", action="store_true", help="kopeeri upcoming/overlap/ failid")
    p.add_argument("--all", action="store_true", help="kopeeri kõik kuud")
    args = p.parse_args()

    if not UPCOMING.is_dir():
        sys.exit(f"VIGA: {UPCOMING} puudub. Käivita enne scripts/split_demo_data.py")
    INCOMING.mkdir(parents=True, exist_ok=True)

    if args.overlap:
        files = sorted((UPCOMING / "overlap").glob("*.csv"))
    else:
        available = {f: MONTH_FILE.match(f.name)[2] for f in UPCOMING.glob("*.csv")
                     if MONTH_FILE.match(f.name)}
        if args.all:
            wanted = set(available.values())
        elif args.first:
            wanted = set(months_between(args.first, args.last or args.first))
        else:
            p.error("anna kuu (YYYY-MM), --overlap või --all")
        files = sorted(f for f, month in available.items() if month in wanted)

    if not files:
        sys.exit("Sobivaid faile ei leitud")
    for f in files:
        shutil.copy2(f, INCOMING / f.name)
        print(f"  {f.name} -> data/incoming/")
    print(f"Kopeeritud {len(files)} faili. Import võtab need järgmisel käivitusel.")


if __name__ == "__main__":
    main()
