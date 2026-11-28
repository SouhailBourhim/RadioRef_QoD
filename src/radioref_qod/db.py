"""Database connection helper."""

from __future__ import annotations

import psycopg

from radioref_qod.config import get_settings


def connect(**kwargs) -> psycopg.Connection:
    s = get_settings()
    return psycopg.connect(
        host=s.pghost,
        port=s.pgport,
        dbname=s.pgdatabase,
        user=s.pguser,
        password=s.pgpassword,
        **kwargs,
    )
