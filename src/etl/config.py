"""Seadistused. Andmebaasiühendus tuleb standardsetest PG* keskkonnamuutujatest
(PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD), mille docker-compose määrab."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "sql"

# Kui suur osa faili ridadest võib kirjetaseme kontrollis tagasi lükata, enne kui
# kogu fail loetakse vigaseks (nt vale vorming või katkine fail).
MAX_REJECTED_SHARE = float(os.environ.get("ETL_MAX_REJECTED_SHARE", "0.1"))

# Kuu andmed asendatakse impordil tervikuna. Kui failis on mõne kuu kohta vähem
# kui see osa andmebaasis olevast ridade arvust, on fail tõenäoliselt poolik ja
# see lükatakse tagasi, et poolik fail ei kustutaks terviklikku kuud.
MIN_MONTH_SHARE = float(os.environ.get("ETL_MIN_MONTH_SHARE", "0.5"))

# Andmekaustad (vt README "Andmed").
DATA_DIR = Path(os.environ.get("ETL_DATA_DIR", ROOT / "data"))
INCOMING_DIR = DATA_DIR / "incoming"
PROCESSED_DIR = DATA_DIR / "processed"
FAILED_DIR = DATA_DIR / "failed"

# Faili, mida on viimase N sekundi jooksul muudetud, ei impordita: see võib alles
# kopeerimisel olla. See jääb järgmisse käivitusse.
MIN_FILE_AGE_SECONDS = float(os.environ.get("ETL_MIN_FILE_AGE_SECONDS", "2"))

# Ajastus: import käivitub iga kuu RUN_DAY. päeval kell RUN_HOUR (UTC).
# Demo jaoks saab selle asendada lühikese intervalliga (ETL_INTERVAL_SECONDS).
RUN_DAY = int(os.environ.get("ETL_RUN_DAY", "1"))
RUN_HOUR = int(os.environ.get("ETL_RUN_HOUR", "6"))
INTERVAL_SECONDS = int(os.environ.get("ETL_INTERVAL_SECONDS") or 0)
# Kui import ebaõnnestub (nt andmebaas pole kättesaadav), proovitakse uuesti
# kuni MAX_RETRIES korda järjest. Esimene ooteaeg on RETRY_SECONDS ja see
# kahekordistub iga katsega (5, 10, 20, 40, 80 min). Seejärel oodatakse
# järgmist ajastatud käivitust, et püsiv viga ei täidaks logi korduvate katsetega.
RETRY_SECONDS = int(os.environ.get("ETL_RETRY_SECONDS", "300"))
MAX_RETRIES = int(os.environ.get("ETL_MAX_RETRIES", "5"))

# Igakuised impordi aruanded (etl.report).
REPORTS_DIR = DATA_DIR / "reports"
