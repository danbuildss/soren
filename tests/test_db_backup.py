"""Backups are complete, verifiable and restorable (ledger included, ids preserved)."""

import gzip
import hashlib
import json
from datetime import timedelta

import psycopg
import pytest

from soren.db.connection import connect
from soren.db.migrate import migrate
from soren.live.resolve import resolve
from soren.ops.backup import (
    NOT_BACKED_UP,
    TABLES,
    export_backup,
    restore_backup,
    verify_backup,
)
from tests.test_db_live import World, live

pytestmark = pytest.mark.db


def counts(c):
    return {t: c.execute(f"select count(*) as n from soren.{t}").fetchone()["n"] for t in TABLES}


def test_export_verify_restore_round_trip(aconn, tmp_path):
    w = World(aconn)
    f1 = w.fixture(w.teams[0], w.teams[1], w.now + timedelta(hours=2))
    live(aconn)
    w.finish(f1, 2, 2)
    resolve(aconn, "en.1", log=lambda s: None)
    before = counts(aconn)
    assert before["forecasts"] == 3 and before["evaluations"] == 3

    m = export_backup(aconn, tmp_path)
    assert {t: v["rows"] for t, v in m["tables"].items()} == before
    verify_backup(tmp_path)

    # Restore into a fresh, empty database. Every live forecast now looks "too late"
    # to the ledger trigger (kickoff has passed in the copy's eyes): restore must cope.
    aconn.execute("drop schema soren cascade")
    migrate(aconn)
    restored = restore_backup(aconn, tmp_path)
    assert counts(aconn) == before == restored
    assert aconn.execute("select min(id) as m from soren.forecasts").fetchone()["m"] == 1
    # identity sequences continue after the restored ids
    top = aconn.execute("select max(id) as m from soren.source_snapshots").fetchone()["m"]
    new = aconn.execute(
        "insert into soren.source_snapshots (provider,resource,url,http_status,content_sha256,"
        "byte_size,payload,first_retrieved_at,last_retrieved_at) values ('t','r','u',200,%s,1,"
        "'[]',now(),now()) returning id", ("0" * 64,)).fetchone()["id"]
    assert new == top + 1
    # ledger triggers are active again after the restore
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        aconn.execute("delete from soren.forecasts")


def test_tampered_backup_is_rejected(aconn, tmp_path):
    World(aconn)
    export_backup(aconn, tmp_path)
    p = tmp_path / "teams.csv.gz"
    rows = gzip.decompress(p.read_bytes()).decode().splitlines()
    p.write_bytes(gzip.compress("\n".join(rows[:-1]).encode() + b"\n"))
    with pytest.raises(ValueError, match="checksum"):
        verify_backup(tmp_path)
    m = json.loads((tmp_path / "manifest.json").read_text())
    m["tables"]["teams"]["sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    (tmp_path / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(ValueError, match="rows"):
        verify_backup(tmp_path)


def test_restore_refuses_non_empty_database(aconn, tmp_path):
    World(aconn)
    export_backup(aconn, tmp_path)
    with pytest.raises(ValueError, match="not empty"):
        restore_backup(aconn, tmp_path)


def test_export_works_inside_a_normal_connection(db_url, tmp_path):
    with connect(db_url) as c:
        World(c)
        c.commit()
        m = export_backup(c, tmp_path)
    assert m["tables"]["teams"]["rows"] == 12


def test_backup_with_a_very_large_payload_verifies_and_restores(aconn, tmp_path):
    # Real FPL/OpenFootball snapshots are far bigger than the csv module's default
    # 131,072-character field limit (backup run 48994717976 failed on exactly this).
    World(aconn)
    big = json.dumps([{"team": "x" * 50, "n": i} for i in range(5000)])
    assert len(big) > 131072
    aconn.execute(
        "insert into soren.source_snapshots (provider,resource,url,http_status,content_sha256,"
        "byte_size,payload,first_retrieved_at,last_retrieved_at) values ('t','big','u',200,%s,%s,"
        "%s::jsonb,now(),now())", (hashlib.sha256(big.encode()).hexdigest(), len(big), big))
    before = counts(aconn)
    export_backup(aconn, tmp_path)
    verify_backup(tmp_path)
    aconn.execute("drop schema soren cascade")
    migrate(aconn)
    restore_backup(aconn, tmp_path)
    assert counts(aconn) == before
    got = aconn.execute(
        "select payload from soren.source_snapshots where resource = 'big'").fetchone()["payload"]
    assert got == json.loads(big)


@pytest.mark.db
def test_every_table_is_backed_up_or_deliberately_left_out(aconn):
    tables = {r["table_name"] for r in aconn.execute(
        "select table_name from information_schema.tables where table_schema='soren' "
        "and table_type='BASE TABLE'").fetchall()}
    assert tables == set(TABLES) | NOT_BACKED_UP
    # chat ids and message text never go into the (publicly downloadable) backups
    assert not NOT_BACKED_UP & set(TABLES)
