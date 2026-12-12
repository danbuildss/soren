import shutil

import pytest

from soren.db.connection import connect
from soren.db.migrate import MIGRATIONS_DIR, migrate

pytestmark = pytest.mark.db


def test_migrate_is_idempotent(db_url):
    with connect(db_url, autocommit=True) as c:
        assert migrate(c) == ["0003_app_role.sql"]  # grants are re-runnable


def test_editing_an_applied_migration_is_refused(db_url, tmp_path):
    d = tmp_path / "m"
    shutil.copytree(MIGRATIONS_DIR, d)
    (d / "0001_foundation.sql").write_text((d / "0001_foundation.sql").read_text() + "\n-- edit")
    with connect(db_url, autocommit=True) as c, pytest.raises(RuntimeError, match="changed"):
        migrate(c, d)


def test_rls_enabled_on_every_table(db_url):
    with connect(db_url) as c:
        rows = c.execute("select tablename, rowsecurity from pg_tables where schemaname='soren' "
                         "and tablename <> 'schema_migrations'").fetchall()
    assert rows and all(r["rowsecurity"] for r in rows)


def test_app_role_grants_are_least_privilege(db_url):
    with connect(db_url, autocommit=True) as c:
        c.execute("do $$ begin if not exists (select 1 from pg_roles where rolname='soren_app') "
                  "then create role soren_app nologin; end if; end $$")
        migrate(c)
        def has(table, priv):
            return c.execute("select has_table_privilege('soren_app', %s, %s) ok",
                             (f"soren.{table}", priv)).fetchone()["ok"]
        assert has("fixtures", "INSERT") and has("fixtures", "UPDATE")
        assert not has("fixtures", "DELETE")
        assert has("forecasts", "INSERT") and has("forecasts", "SELECT")
        assert not has("forecasts", "UPDATE") and not has("forecasts", "DELETE")
        assert not has("resolutions", "UPDATE")
