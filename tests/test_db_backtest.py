"""Backtest data loading from Postgres and storage in the append-only ledger."""

from datetime import UTC, datetime, timedelta

import pytest

from soren.evaluation.backtest import run_backtest
from soren.evaluation.data import load_finished
from soren.evaluation.ledger import store_backtest
from soren.models.dixon_coles import DixonColes
from soren.models.frequency import LeagueFrequency
from tests.synthetic import league

pytestmark = pytest.mark.db


@pytest.fixture
def loaded(aconn):
    c = aconn
    df = league(n_teams=6, seasons=3)
    c.execute("insert into soren.competitions values ('en.1','EPL','England','league',"
              "'Europe/London',true)")
    seasons = {}
    for label in df.season.unique():
        seasons[label] = c.execute("insert into soren.seasons (competition_code,label) "
                                   "values ('en.1',%s) returning id", (label,)).fetchone()["id"]
    teams = sorted(set(df.home) | set(df.away))
    for t in teams:
        c.execute("insert into soren.teams (id,name) values (%s,%s)", (t, t))
    with c.cursor() as cur:
        cur.executemany(
            "insert into soren.fixtures (competition_code,season_id,home_team_id,away_team_id,"
            "kickoff_date,kickoff_utc,status,home_goals,away_goals) "
            "values ('en.1',%s,%s,%s,%s,%s,'finished',%s,%s)",
            [(seasons[r.season], r.home, r.away, r.kickoff_utc.date(),
              r.kickoff_utc.to_pydatetime(), r.hg, r.ag) for r in df.itertuples()])
    # A fixture whose result never arrived must never be used as a result.
    last = seasons[df.season.max()]
    ko = datetime(2030, 1, 5, 15, tzinfo=UTC)
    c.execute("insert into soren.teams (id,name) values ('ghost','Ghost')")
    c.execute("insert into soren.fixtures (competition_code,season_id,home_team_id,away_team_id,"
              "kickoff_date,kickoff_utc,status) values ('en.1',%s,'ghost',%s,%s,%s,"
              "'result_unavailable')", (last, teams[0], ko.date(), ko))
    return df


def test_load_finished_skips_unavailable_results(aconn, loaded):
    df = load_finished(aconn, "en.1")
    assert len(df) == len(loaded)
    assert "ghost" not in set(df.home)
    assert df.outcome.isin([0, 1, 2]).all()
    assert (df.known_after == df.kickoff_utc + timedelta(hours=3)).all()


def test_store_backtest_is_append_only_and_idempotent(aconn, loaded):
    df = load_finished(aconn, "en.1")
    models = [LeagueFrequency(), DixonColes()]  # 90 matches: Dixon-Coles abstains
    res = run_backtest(df, models, [df.season.max()], "en.1")
    stored = store_backtest(aconn, res)
    n = len(res.test)
    assert stored == {m.version_id: n for m in models}
    rows = aconn.execute("select model_version_id, abstained, abstain_reason, training_cutoff,"
                         " f.kickoff_utc from soren.forecasts join soren.fixtures f "
                         "on f.id = fixture_id").fetchall()
    assert len(rows) == 2 * n
    assert all(r["training_cutoff"] < r["kickoff_utc"] for r in rows)
    assert any(r["abstained"] and r["abstain_reason"] == "not enough training matches"
               for r in rows)
    # Same models, same data: nothing new is written, nothing is overwritten.
    assert store_backtest(aconn, res) == {m.version_id: 0 for m in models}
    mv = aconn.execute("select id, params from soren.model_versions order by id").fetchall()
    assert {r["id"] for r in mv} == {m.version_id for m in models}
