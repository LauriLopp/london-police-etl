"""Faili- ja kirjetaseme kontrollide testid (andmebaasi ei vaja).

Käivitamine: docker compose run --rm app pytest
"""

from pathlib import Path

import pytest

from etl.datasets import OUTCOMES, STOP_SEARCH, STREET
from etl.file_checks import FileCheckError, detect_dataset, inspect_file, read_header
from etl.row_checks import INFO, REJECTED, WARNING, check_outcomes, check_stop_search, check_street

CRIME_ID = "324a40f7da5f81b2f6c96bc6fe3e300173782e3342f40921c53fb7dd3c5fec2d"


def street_row(**overrides) -> dict:
    row = {
        "Crime ID": CRIME_ID, "Month": "2014-06",
        "Reported by": "City of London Police", "Falls within": "City of London Police",
        "Longitude": "-0.113767", "Latitude": "51.517372",
        "Location": "On or near Stone Buildings", "LSOA code": "E01000914",
        "LSOA name": "Camden 028B", "Crime type": "Vehicle crime",
        "Last outcome category": "Investigation complete; no suspect identified", "Context": "",
    }
    row.update(overrides)
    return row


def stop_row(**overrides) -> dict:
    row = {
        "Type": "Person search", "Date": "2015-03-02T16:40:00+00:00",
        "Part of a policing operation": "", "Policing operation": "",
        "Latitude": "", "Longitude": "", "Gender": "Male", "Age range": "25-34",
        "Self-defined ethnicity": "", "Officer-defined ethnicity": "Asian",
        "Legislation": "Police and Criminal Evidence Act 1984 (section 1)",
        "Object of search": "Stolen goods", "Outcome": "Suspect arrested",
        "Outcome linked to object of search": "True",
        "Removal of more than just outer clothing": "False",
    }
    row.update(overrides)
    return row


def codes(issues, severity=None):
    return {i.code for i in issues if severity is None or i.severity == severity}


# --- kirjetase: kuriteod -----------------------------------------------------

def test_valid_street_row_has_no_issues():
    assert check_street(street_row()) == []


def test_anti_social_behaviour_without_id_is_valid():
    row = street_row(**{"Crime ID": "", "Crime type": "Anti-social behaviour",
                        "Last outcome category": ""})
    assert check_street(row) == []


def test_missing_location_is_valid():
    row = street_row(Longitude="", Latitude="", Location="No Location",
                     **{"LSOA code": "", "LSOA name": ""})
    assert check_street(row) == []


@pytest.mark.parametrize("overrides, code", [
    ({"Month": "2014-13"}, "invalid_month"),
    ({"Month": "06/2014"}, "invalid_month"),
    ({"Month": "2999-01"}, "future_date"),
    ({"Crime ID": "abc"}, "invalid_crime_id"),
    ({"Crime type": ""}, "missing_value"),
    ({"Reported by": " "}, "missing_value"),
    ({"Latitude": "abc"}, "invalid_coordinate"),
    ({"Latitude": "10.5"}, "invalid_coordinate"),      # väljaspool Suurbritanniat
    ({"Longitude": ""}, "partial_coordinates"),
    ({"LSOA code": "X01000914"}, "invalid_lsoa"),
    ({"LSOA name": "Camden"}, "invalid_lsoa"),
    ({"LSOA name": ""}, "partial_lsoa"),
])
def test_street_rejections(overrides, code):
    assert code in codes(check_street(street_row(**overrides)), REJECTED)


def test_street_outside_london_is_info():
    issues = check_street(street_row(**{"LSOA name": "Basildon 001A"}))
    assert "outside_london" in codes(issues, INFO)
    assert not codes(issues, REJECTED) and not codes(issues, WARNING)


@pytest.mark.parametrize("overrides, code", [
    ({"Crime type": "Alien abduction"}, "unknown_category"),
    ({"Context": "lisainfo"}, "unexpected_value"),
    ({"Crime ID": ""}, "missing_crime_id"),            # ID puudub, kuid liik ei ole ASB
])
def test_street_warnings_do_not_reject(overrides, code):
    issues = check_street(street_row(**overrides))
    assert code in codes(issues, WARNING)
    assert not codes(issues, REJECTED)


# --- kirjetase: menetlustulemused -------------------------------------------

def test_outcome_requires_crime_id():
    row = {k: v for k, v in street_row().items()
           if k not in ("Crime type", "Last outcome category", "Context")}
    row["Outcome type"] = "Suspect charged"
    assert check_outcomes(row) == []
    row["Crime ID"] = ""
    assert "missing_value" in codes(check_outcomes(row), REJECTED)


# --- kirjetase: läbiotsimised -----------------------------------------------

def test_valid_stop_search_row_has_no_issues():
    assert check_stop_search(stop_row()) == []


@pytest.mark.parametrize("overrides, code", [
    ({"Date": "2015-03-02"}, "invalid_date"),          # ajavöönd puudub
    ({"Date": "eile"}, "invalid_date"),
    ({"Outcome": ""}, "missing_value"),
    ({"Outcome linked to object of search": "yes"}, "invalid_boolean"),
])
def test_stop_search_rejections(overrides, code):
    assert code in codes(check_stop_search(stop_row(**overrides)), REJECTED)


def test_stop_search_policing_operation_value_is_warning():
    issues = check_stop_search(stop_row(**{"Policing operation": "Op X"}))
    assert codes(issues) == {"unexpected_value"}


# --- failitase ---------------------------------------------------------------

@pytest.mark.parametrize("ds", [STREET, OUTCOMES, STOP_SEARCH])
def test_dataset_detected_from_header(ds):
    assert detect_dataset(ds.source_columns) is ds
    assert detect_dataset(list(reversed(ds.source_columns))) is ds   # järjekord ei loe


def test_header_with_missing_column_fails():
    with pytest.raises(FileCheckError) as e:
        detect_dataset(STREET.source_columns[:-1])
    assert e.value.code == "header_mismatch"


def test_unknown_header_fails():
    with pytest.raises(FileCheckError) as e:
        detect_dataset(["a", "b"])
    assert e.value.code == "unknown_header"


def test_duplicate_columns_fail():
    with pytest.raises(FileCheckError) as e:
        detect_dataset(STREET.source_columns + ["Month"])
    assert e.value.code == "duplicate_columns"


def test_bom_is_detected_and_stripped(tmp_path: Path):
    f = tmp_path / "x.csv"
    f.write_bytes(b"\xef\xbb\xbf" + ",".join(STREET.source_columns).encode() + b"\n")
    assert inspect_file(f).has_bom
    assert read_header(f) == STREET.source_columns


def test_non_utf8_file_fails(tmp_path: Path):
    f = tmp_path / "x.csv"
    f.write_bytes("Kuu,Märkus\n".encode("latin-1"))
    with pytest.raises(FileCheckError) as e:
        read_header(f)
    assert e.value.code == "encoding_error"
