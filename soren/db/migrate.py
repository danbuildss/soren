"""Minimal ordered SQL migration runner. Each file runs once, in its own transaction.
Files whose name contains '_app_role' are re-runnable grants and run every time."""

from __future__ import annotations

import hashlib
from pathlib import Path

import psycopg

from soren.config import ROOT

MIGRATIONS_DIR = ROOT / "migrations"


def migrate(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    applied_now: list[str] = []
    with conn.transaction():
        conn.execute("create schema if not exists soren")
        conn.execute(
            "create table if not exists soren.schema_migrations ("
            " name text primary key, sha256 text not null,"
            " applied_at timestamptz not null default now())"
        )
    done = {r["name"]: r["sha256"] for r in conn.execute(
        "select name, sha256 from soren.schema_migrations").fetchall()}
    for path in sorted(directory.glob("*.sql")):
        sql = path.read_text()
        digest = hashlib.sha256(sql.encode()).hexdigest()
        rerunnable = "_app_role" in path.name
        if path.name in done and not rerunnable:
            if done[path.name] != digest:
                raise RuntimeError(
                    f"migration {path.name} changed after it was applied; "
                    "write a new migration instead of editing an applied one"
                )
            continue
        with conn.transaction():
            conn.execute(sql)
            conn.execute(
                "insert into soren.schema_migrations (name, sha256) values (%s, %s) "
                "on conflict (name) do update set sha256 = excluded.sha256, applied_at = now()",
                (path.name, digest),
            )
        applied_now.append(path.name)
    return applied_now
