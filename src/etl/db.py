"""Andmebaasiühendus."""

import psycopg


def connect() -> psycopg.Connection:
    # Ühenduse parameetrid tulevad PG* keskkonnamuutujatest.
    return psycopg.connect(application_name="police-etl")
