from __future__ import annotations

import psycopg
from psycopg.rows import dict_row


def connect(url: str, *, autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(url, autocommit=autocommit, row_factory=dict_row,
                           application_name="soren")
