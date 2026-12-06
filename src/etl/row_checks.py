"""Kirjetaseme kontrollid.

Iga rida kontrollitakse enne staging'usse kirjutamist. Kontroll ei muuda rida:
staging saab alati algväärtused. Leitud probleemid salvestatakse
ops.data_issue tabelisse ja transform jätab `rejected` read vahele.

Raskusastmed:
  rejected - rida ei jõua core'i (nt puudub võtmeväli või vigane kuupäev);
  warning  - rida jõuab core'i, kuid väärtus vajab tähelepanu;
  info     - teadaolev omadus, mis ei ole viga.

Kontrollid, mis vajavad mitut rida korraga (duplikaadid, vastuolud sama
Crime ID ridade vahel), tehakse transformi SQL-is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

REJECTED, WARNING, INFO = "rejected", "warning", "info"


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str
    column: str | None = None
    details: str | None = None


MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
CRIME_ID_RE = re.compile(r"^[0-9a-f]{64}$")
COORD_RE = re.compile(r"^-?\d{1,3}(\.\d+)?$")
LSOA_CODE_RE = re.compile(r"^[EW]01\d{6}$")
LSOA_NAME_RE = re.compile(r"^(?P<authority>.+) \d{3}[A-Z]$")

# Suurbritannia piirid. Väljaspool neid on koordinaat kindlasti vigane.
LAT_RANGE = (49.0, 61.0)
LON_RANGE = (-9.0, 2.5)

# Teadaolevad väärtused (lähteandmete profileerimise põhjal). Uus väärtus ei ole
# viga, kuid tähendab muutust allikas ja logitakse hoiatusena.
CRIME_TYPES = {
    "Anti-social behaviour", "Bicycle theft", "Burglary", "Criminal damage and arson",
    "Drugs", "Other crime", "Other theft", "Possession of weapons", "Public order",
    "Robbery", "Shoplifting", "Theft from the person", "Vehicle crime",
    "Violence and sexual offences",
}
ANTI_SOCIAL = "Anti-social behaviour"
OUTCOME_CATEGORIES = {
    "Action to be taken by another organisation", "Awaiting court outcome",
    "Court case unable to proceed", "Court result unavailable",
    "Defendant found not guilty", "Defendant sent to Crown Court",
    "Formal action is not in the public interest",
    "Further investigation is not in the public interest",
    "Investigation complete; no suspect identified", "Local resolution",
    "Offender deprived of property", "Offender fined", "Offender given a caution",
    "Offender given a drugs possession warning", "Offender given absolute discharge",
    "Offender given community sentence", "Offender given conditional discharge",
    "Offender given penalty notice", "Offender given suspended prison sentence",
    "Offender ordered to pay compensation", "Offender otherwise dealt with",
    "Offender sent to prison", "Status update unavailable", "Suspect charged",
    "Suspect charged as part of another case", "Unable to prosecute suspect",
    "Under investigation",
}
SEARCH_TYPES = {"Person search", "Vehicle search", "Person and Vehicle search"}
GENDERS = {"Male", "Female", "Other"}
AGE_RANGES = {"under 10", "10-17", "18-24", "25-34", "over 34"}
OFFICER_ETHNICITIES = {"White", "Black", "Asian", "Other", "Mixed"}
LEGISLATIONS = {
    "Misuse of Drugs Act 1971 (section 23)",
    "Police and Criminal Evidence Act 1984 (section 1)",
    "Criminal Justice Act 1988 (section 139B)",
    "Firearms Act 1968 (section 47)",
    "Criminal Justice and Public Order Act 1994 (section 60)",
}
SEARCH_OBJECTS = {
    "Controlled drugs", "Articles for use in criminal damage", "Firearms", "Stolen goods",
    "Anything to threaten or harm anyone", "Article for use in theft", "Offensive weapons",
    "Evidence of offences under the Act", "Fireworks",
}
SEARCH_OUTCOMES = {
    "Nothing found - no further action", "Suspect arrested",
    "Offender given drugs possession warning", "Offender given penalty notice",
    "Local resolution", "Suspect summonsed to court", "Offender cautioned",
    "Article found - Detailed outcome unavailable",
}
BOOLEANS = {"True", "False"}

# Londoni 32 linnaosa ja City of London.
LONDON_AUTHORITIES = {
    "City of London", "Barking and Dagenham", "Barnet", "Bexley", "Brent", "Bromley",
    "Camden", "Croydon", "Ealing", "Enfield", "Greenwich", "Hackney",
    "Hammersmith and Fulham", "Haringey", "Harrow", "Havering", "Hillingdon",
    "Hounslow", "Islington", "Kensington and Chelsea", "Kingston upon Thames",
    "Lambeth", "Lewisham", "Merton", "Newham", "Redbridge", "Richmond upon Thames",
    "Southwark", "Sutton", "Tower Hamlets", "Waltham Forest", "Wandsworth",
    "Westminster",
}


def current_month() -> str:
    return date.today().strftime("%Y-%m")


# --- abifunktsioonid ---------------------------------------------------------

def _required(row: dict, columns: list[str]) -> list[Issue]:
    return [Issue("missing_value", REJECTED, c, "Kohustuslik väli on tühi")
            for c in columns if not row[c].strip()]


def _month(row: dict, column: str) -> list[Issue]:
    v = row[column]
    if not v:
        return []  # puudumine on juba _required kontrollis
    if not MONTH_RE.match(v):
        return [Issue("invalid_month", REJECTED, column, f"Oodati YYYY-MM, saadi '{v}'")]
    if v > current_month():
        return [Issue("future_date", REJECTED, column, f"Kuu {v} on tulevikus")]
    return []


def _coordinates(row: dict) -> list[Issue]:
    lat, lon = row["Latitude"], row["Longitude"]
    if not lat and not lon:
        return []
    if not lat or not lon:
        return [Issue("partial_coordinates", REJECTED, "Latitude/Longitude",
                      f"Üks koordinaat puudub: lat='{lat}', lon='{lon}'")]
    for col, v, (lo, hi) in (("Latitude", lat, LAT_RANGE), ("Longitude", lon, LON_RANGE)):
        if not COORD_RE.match(v):
            return [Issue("invalid_coordinate", REJECTED, col, f"Ei ole arv: '{v}'")]
        if not lo <= float(v) <= hi:
            return [Issue("invalid_coordinate", REJECTED, col,
                          f"{v} on väljaspool Suurbritanniat ({lo}..{hi})")]
    return []


def _lsoa(row: dict) -> list[Issue]:
    code, name = row["LSOA code"], row["LSOA name"]
    if not code and not name:
        return []
    if not code or not name:
        return [Issue("partial_lsoa", REJECTED, "LSOA code/LSOA name",
                      f"LSOA kood või nimi puudub: '{code}' / '{name}'")]
    if not LSOA_CODE_RE.match(code):
        return [Issue("invalid_lsoa", REJECTED, "LSOA code", f"Vigane LSOA kood '{code}'")]
    m = LSOA_NAME_RE.match(name)
    if not m:
        return [Issue("invalid_lsoa", REJECTED, "LSOA name",
                      f"LSOA nimi ei ole kujul 'omavalitsus 000A': '{name}'")]
    if m["authority"] not in LONDON_AUTHORITIES:
        return [Issue("outside_london", WARNING, "LSOA name",
                      f"Asukoht väljaspool Londonit: {m['authority']}")]
    return []


def _category(row: dict, column: str, known: set[str]) -> list[Issue]:
    v = row[column]
    if v and v not in known:
        return [Issue("unknown_category", WARNING, column, f"Uus väärtus '{v}'")]
    return []


def _boolean(row: dict, column: str) -> list[Issue]:
    v = row[column]
    if v and v not in BOOLEANS:
        return [Issue("invalid_boolean", REJECTED, column, f"Oodati True/False, saadi '{v}'")]
    return []


def _expected_empty(row: dict, column: str) -> list[Issue]:
    # Veerg on lähteandmetes alati tühi ja core'is puudub. Väärtuse ilmumine
    # tähendaks, et allikas on muutunud ja andmed läheksid kaotsi.
    if row[column].strip():
        return [Issue("unexpected_value", WARNING, column,
                      f"Veerg on tavaliselt tühi ega jõua core'i: '{row[column][:100]}'")]
    return []


# --- andmestike kontrollid ---------------------------------------------------

def check_street(row: dict) -> list[Issue]:
    issues = _required(row, ["Month", "Reported by", "Falls within", "Crime type"])
    issues += _month(row, "Month")
    crime_id = row["Crime ID"]
    if crime_id and not CRIME_ID_RE.match(crime_id):
        issues.append(Issue("invalid_crime_id", REJECTED, "Crime ID",
                            f"Oodati 64 kuueteistkümnendmärki, saadi '{crime_id[:80]}'"))
    if not crime_id and row["Crime type"] and row["Crime type"] != ANTI_SOCIAL:
        # Identifikaator puudub tavaliselt ainult antisotsiaalsel käitumisel.
        issues.append(Issue("missing_crime_id", WARNING, "Crime ID",
                            f"Identifikaator puudub, liik '{row['Crime type']}'"))
    issues += _coordinates(row)
    issues += _lsoa(row)
    issues += _category(row, "Crime type", CRIME_TYPES)
    issues += _category(row, "Last outcome category", OUTCOME_CATEGORIES)
    issues += _expected_empty(row, "Context")
    return issues


def check_outcomes(row: dict) -> list[Issue]:
    issues = _required(row, ["Crime ID", "Month", "Reported by", "Falls within", "Outcome type"])
    issues += _month(row, "Month")
    crime_id = row["Crime ID"]
    if crime_id and not CRIME_ID_RE.match(crime_id):
        issues.append(Issue("invalid_crime_id", REJECTED, "Crime ID",
                            f"Oodati 64 kuueteistkümnendmärki, saadi '{crime_id[:80]}'"))
    # Asukohta core'i ei salvestata (kattub kuriteo asukohaga), kuid vigane
    # väärtus viitab vigasele reale.
    issues += _coordinates(row)
    issues += [i for i in _lsoa(row) if i.code != "outside_london"]
    issues += _category(row, "Outcome type", OUTCOME_CATEGORIES)
    return issues


def check_stop_search(row: dict) -> list[Issue]:
    issues = _required(row, ["Type", "Date", "Outcome"])
    v = row["Date"]
    if v:
        try:
            ts = datetime.fromisoformat(v)
            if ts.tzinfo is None:
                issues.append(Issue("invalid_date", REJECTED, "Date", f"Ajavöönd puudub: '{v}'"))
            elif v[:7] > current_month():
                issues.append(Issue("future_date", REJECTED, "Date", f"Kuupäev {v} on tulevikus"))
        except ValueError:
            issues.append(Issue("invalid_date", REJECTED, "Date", f"Oodati ISO 8601, saadi '{v}'"))
    issues += _coordinates(row)
    for col in ("Part of a policing operation", "Outcome linked to object of search",
                "Removal of more than just outer clothing"):
        issues += _boolean(row, col)
    issues += _category(row, "Type", SEARCH_TYPES)
    issues += _category(row, "Gender", GENDERS)
    issues += _category(row, "Age range", AGE_RANGES)
    issues += _category(row, "Officer-defined ethnicity", OFFICER_ETHNICITIES)
    issues += _category(row, "Legislation", LEGISLATIONS)
    issues += _category(row, "Object of search", SEARCH_OBJECTS)
    issues += _category(row, "Outcome", SEARCH_OUTCOMES)
    issues += _expected_empty(row, "Policing operation")
    return issues


CHECKS = {
    "street": check_street,
    "outcomes": check_outcomes,
    "stop_search": check_stop_search,
}


def row_month(dataset: str, row: dict) -> str | None:
    """Rea kuu (YYYY-MM) impordi logi jaoks või None, kui see pole tuvastatav."""
    v = row["Date"][:7] if dataset == "stop_search" else row["Month"]
    return v if MONTH_RE.match(v) else None
