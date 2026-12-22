"""Backup and restore of every Soren table as gzipped CSV, plus a manifest.

Export needs only SELECT (works with the restricted soren_app login). Restore is an
admin-only, emergency operation into a freshly migrated, EMPTY database: it loads rows
exactly as saved, ids included. Ledger triggers are bypassed only for that session
(session_replication_role = replica, which needs an admin login), because they would
otherwise reject, as "too late", forecasts that were valid when they were made.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

# Parents before children, so a restore satisfies foreign keys in order.
TABLES = [
    "schema_migrations", "competitions", "seasons", "teams", "provider_mappings",
    "source_snapshots", "fixtures", "fixture_observations", "data_quality_issues",
    "agent_runs", "api_requests", "model_versions", "forecasts", "resolutions",
    "evaluations", "telegram_state", "ai_usage", "market_odds", "polymarket_markets",
    "polymarket_quotes", "polymarket_history", "player_availability", "paper_positions",
]
# Never backed up: backups are GitHub artifacts and the repository is public, so anyone
# signed in to GitHub can download them. These tables hold chat ids and message text;
# losing them in a disaster costs nothing that matters (at worst one repeated briefing).
NOT_BACKED_UP = {"telegram_updates", "telegram_sent"}
FORMAT = "soren-backup/1"
# Tables added after the first backups were taken: an older backup without them is still
# valid, and restoring it leaves them empty.
ADDED_LATER = {"telegram_state", "ai_usage", "market_odds", "polymarket_markets",
               "polymarket_quotes", "polymarket_history", "player_availability",
               "paper_positions"}
# Snapshot payloads (whole API responses as jsonb) are far larger than the csv
# module's default 131,072-character field limit, so lift it for row counting.
CSV_FIELD_LIMIT = 2**31 - 1


def _order_by(conn, table: str) -> str:
    has_id = conn.execute(
        "select exists (select 1 from information_schema.columns where table_schema='soren' "
        "and table_name=%s and column_name='id') as e", (table,)).fetchone()["e"]
    return "id" if has_id else "1"


def export_backup(conn, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"format": FORMAT, "exported_at": datetime.now(UTC).isoformat(),
                "tables": {}}
    with conn.transaction():
        # One consistent snapshot of the whole database.
        conn.execute("set transaction isolation level repeatable read, read only")
        for t in TABLES:
            path = out_dir / f"{t}.csv.gz"
            with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as fh, \
                    conn.cursor() as cur:
                with cur.copy(f"copy (select * from soren.{t} order by {_order_by(conn, t)}) "
                              "to stdout with (format csv, header true)") as cp:
                    for chunk in cp:
                        fh.write(bytes(chunk))
            rows = conn.execute(f"select count(*) as n from soren.{t}").fetchone()["n"]
            manifest["tables"][t] = {"file": path.name, "rows": rows,
                                     "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def verify_backup(backup_dir: Path) -> dict:
    """Check every file against the manifest (hash and row count). Raises on mismatch."""
    manifest = json.loads((backup_dir / "manifest.json").read_text())
    if manifest.get("format") != FORMAT:
        raise ValueError(f"unknown backup format {manifest.get('format')!r}")
    missing = [t for t in TABLES if t not in manifest["tables"] and t not in ADDED_LATER]
    if missing:
        raise ValueError(f"backup is missing tables: {', '.join(missing)}")
    for meta in manifest["tables"].values():
        path = backup_dir / meta["file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
            raise ValueError(f"{path.name}: checksum mismatch")
        previous = csv.field_size_limit(CSV_FIELD_LIMIT)
        try:
            with gzip.open(path, "rt", newline="", encoding="utf-8") as fh:
                n = sum(1 for _ in csv.reader(fh)) - 1   # minus the header
        finally:
            csv.field_size_limit(previous)
        if n != meta["rows"]:
            raise ValueError(f"{path.name}: {n} rows, manifest says {meta['rows']}")
    return manifest


def restore_backup(conn, backup_dir: Path) -> dict:
    """Load a verified backup into an empty, migrated database (admin connection)."""
    manifest = verify_backup(backup_dir)
    with conn.transaction():
        for t in TABLES:
            if t == "schema_migrations":
                continue
            if conn.execute(f"select exists (select 1 from soren.{t}) as e").fetchone()["e"]:
                raise ValueError(f"soren.{t} is not empty; restore only into an empty database")
        conn.execute("set local session_replication_role = replica")
        for t in TABLES:
            if t == "schema_migrations" or t not in manifest["tables"]:
                continue   # a table added after this backup was taken stays empty
            meta = manifest["tables"][t]
            with gzip.open(backup_dir / meta["file"], "rb") as fh, conn.cursor() as cur:
                with cur.copy(f"copy soren.{t} from stdin with (format csv, header true)") as cp:
                    while chunk := fh.read(1 << 20):
                        cp.write(chunk)
            ident = conn.execute(
                "select pg_get_serial_sequence(%s, 'id') as s", (f"soren.{t}",)
            ).fetchone()["s"] if _order_by(conn, t) == "id" else None
            if ident:
                conn.execute(f"select setval(%s, coalesce((select max(id) from soren.{t}), 0) + 1,"
                             " false)", (ident,))
    return {t: m["rows"] for t, m in manifest["tables"].items()}
