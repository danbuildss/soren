"""Forecast-ledger guarantees are enforced by Postgres itself, for every client."""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest

pytestmark = pytest.mark.db


@pytest.fixture
def setup(aconn):
    c = aconn
    c.execute("insert into soren.competitions values ('en.1','EPL','England','league',"
              "'Europe/London',true)")
    sid = c.execute("insert into soren.seasons (competition_code,label) values ('en.1','2026-27')"
                    " returning id").fetchone()["id"]
    c.execute("insert into soren.teams (id,name) values ('arsenal','Arsenal'),('chelsea','Chelsea'),"
              "('everton','Everton')")
    now = datetime.now(UTC)

    def fixture(home, away, kickoff):
        return c.execute(
            "insert into soren.fixtures (competition_code,season_id,home_team_id,away_team_id,"
            "kickoff_date,kickoff_utc,status) values ('en.1',%s,%s,%s,%s,%s,'scheduled') "
            "returning id", (sid, home, away, (kickoff or now).date(), kickoff)).fetchone()["id"]

    c.execute("insert into soren.model_versions (id,family,version) values ('dc@0.1','dixon-coles','0.1')")
    return {
        "future": fixture("arsenal", "chelsea", now + timedelta(days=1)),
        "past": fixture("chelsea", "arsenal", now - timedelta(hours=1)),
        "no_time": fixture("everton", "arsenal", None),
        "now": now,
    }


def ins(c, fixture_id, kind="live", cutoff=None, probs=(0.5, 0.3, 0.2), revision=1,
        supersedes=None, generated_at=None):
    cutoff = cutoff or datetime.now(UTC) - timedelta(days=1)
    cols = "fixture_id,model_version_id,kind,revision,supersedes_id,training_cutoff,p_home,p_draw,p_away"
    vals = [fixture_id, "dc@0.1", kind, revision, supersedes, cutoff, *probs]
    if generated_at:
        cols += ",generated_at"
        vals.append(generated_at)
    ph = ",".join(["%s"] * len(vals))
    return c.execute(f"insert into soren.forecasts ({cols}) values ({ph}) returning id, generated_at",
                     vals).fetchone()


def test_live_forecast_before_kickoff_is_accepted(aconn, setup):
    row = ins(aconn, setup["future"])
    assert row["id"]


def test_forecasts_cannot_be_updated_deleted_or_truncated(aconn, setup):
    fid = ins(aconn, setup["future"])["id"]
    for sql in (f"update soren.forecasts set p_home=0.9, p_draw=0.05, p_away=0.05 where id={fid}",
                f"delete from soren.forecasts where id={fid}",
                "truncate soren.forecasts cascade"):
        with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
            aconn.execute(sql)
    assert aconn.execute("select p_home from soren.forecasts").fetchone()["p_home"] == 0.5


def test_retrospective_live_forecast_is_rejected(aconn, setup):
    with pytest.raises(psycopg.errors.RaiseException, match="kicked off"):
        ins(aconn, setup["past"])


def test_live_forecast_needs_confirmed_kickoff_time(aconn, setup):
    with pytest.raises(psycopg.errors.RaiseException, match="no confirmed kickoff"):
        ins(aconn, setup["no_time"])


def test_client_cannot_backdate_a_live_forecast(aconn, setup):
    fake = datetime(2020, 1, 1, tzinfo=UTC)
    row = ins(aconn, setup["future"], generated_at=fake)
    assert row["generated_at"] > setup["now"] - timedelta(minutes=1)


def test_backtest_cutoff_must_precede_kickoff(aconn, setup):
    kickoff = setup["now"] - timedelta(hours=1)
    ins(aconn, setup["past"], kind="backtest", cutoff=kickoff - timedelta(days=1))
    with pytest.raises(psycopg.errors.RaiseException, match="training cutoff"):
        ins(aconn, setup["past"], kind="backtest", cutoff=kickoff, revision=2)


@pytest.mark.parametrize("probs", [(0.5, 0.3, 0.3), (1.2, -0.1, -0.1), (0.5, 0.5, None)])
def test_probabilities_must_be_valid(aconn, setup, probs):
    with pytest.raises(psycopg.errors.CheckViolation):
        ins(aconn, setup["future"], probs=probs)


def test_revisions_must_chain(aconn, setup):
    first = ins(aconn, setup["future"])["id"]
    with pytest.raises(psycopg.errors.RaiseException, match="supersede"):
        ins(aconn, setup["future"], revision=2)  # no supersedes_id
    second = ins(aconn, setup["future"], revision=2, supersedes=first)["id"]
    with pytest.raises(psycopg.errors.UniqueViolation):
        ins(aconn, setup["future"], revision=2, supersedes=first)
    assert second > first


def test_resolutions_are_append_only_and_consistent(aconn, setup):
    f = setup["past"]
    with pytest.raises(psycopg.errors.CheckViolation):
        aconn.execute("insert into soren.resolutions (fixture_id,outcome,home_goals,away_goals,"
                      "verified_by) values (%s,'home',0,1,'[]')", (f,))
    with pytest.raises(psycopg.errors.CheckViolation):
        aconn.execute("insert into soren.resolutions (fixture_id,outcome,verified_by) "
                      "values (%s,'draw','[]')", (f,))
    rid = aconn.execute("insert into soren.resolutions (fixture_id,outcome,verified_by) values "
                        "(%s,'postponed','[]') returning id", (f,)).fetchone()["id"]
    with pytest.raises(psycopg.errors.RaiseException):
        aconn.execute("update soren.resolutions set outcome='cancelled' where id=%s", (rid,))
    with pytest.raises(psycopg.errors.UniqueViolation):  # one current resolution per fixture
        aconn.execute("insert into soren.resolutions (fixture_id,outcome,home_goals,away_goals,"
                      "verified_by) values (%s,'away',0,1,'[]')", (f,))
    aconn.execute("insert into soren.resolutions (fixture_id,outcome,home_goals,away_goals,"
                  "verified_by,supersedes_id) values (%s,'away',0,1,'[]',%s)", (f, rid))
