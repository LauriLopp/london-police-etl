"""Andmestike kirjeldused: lähtefaili veerud ja neile vastavad staging-veerud."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Dataset:
    name: str                          # = staging tabeli ja transformi SQL faili nimi
    columns: tuple[tuple[str, str], ...]  # (CSV päis, staging veerg)
    month_column: str                  # CSV veerg, millest kuu tuletatakse

    @property
    def source_columns(self) -> list[str]:
        return [src for src, _ in self.columns]

    @property
    def staging_columns(self) -> list[str]:
        return [dst for _, dst in self.columns]


STREET = Dataset(
    name="street",
    columns=(
        ("Crime ID", "crime_id"),
        ("Month", "month"),
        ("Reported by", "reported_by"),
        ("Falls within", "falls_within"),
        ("Longitude", "longitude"),
        ("Latitude", "latitude"),
        ("Location", "location"),
        ("LSOA code", "lsoa_code"),
        ("LSOA name", "lsoa_name"),
        ("Crime type", "crime_type"),
        ("Last outcome category", "last_outcome_category"),
        ("Context", "context"),
    ),
    month_column="Month",
)

OUTCOMES = Dataset(
    name="outcomes",
    columns=(
        ("Crime ID", "crime_id"),
        ("Month", "month"),
        ("Reported by", "reported_by"),
        ("Falls within", "falls_within"),
        ("Longitude", "longitude"),
        ("Latitude", "latitude"),
        ("Location", "location"),
        ("LSOA code", "lsoa_code"),
        ("LSOA name", "lsoa_name"),
        ("Outcome type", "outcome_type"),
    ),
    month_column="Month",
)

STOP_SEARCH = Dataset(
    name="stop_search",
    columns=(
        ("Type", "type"),
        ("Date", "date"),
        ("Part of a policing operation", "part_of_a_policing_operation"),
        ("Policing operation", "policing_operation"),
        ("Latitude", "latitude"),
        ("Longitude", "longitude"),
        ("Gender", "gender"),
        ("Age range", "age_range"),
        ("Self-defined ethnicity", "self_defined_ethnicity"),
        ("Officer-defined ethnicity", "officer_defined_ethnicity"),
        ("Legislation", "legislation"),
        ("Object of search", "object_of_search"),
        ("Outcome", "outcome"),
        ("Outcome linked to object of search", "outcome_linked_to_object_of_search"),
        ("Removal of more than just outer clothing", "removal_of_more_than_just_outer_clothing"),
    ),
    month_column="Date",
)

DATASETS = (STREET, OUTCOMES, STOP_SEARCH)
