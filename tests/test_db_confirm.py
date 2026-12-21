"""Second-source confirmation (football-data.co.uk, D-009): observations only, never edits."""

import pytest

from soren.errors import UnknownTeamError
from soren.jobs.confirm_results import confirm_results
from soren.live.resolve import resolve
from soren.ops.health import run_health
from soren.providers import football_data_uk as fduk
from soren.reports.coverage import confirmed_from_db
from soren.reports.live import gather, render_markdown
from tests.conftest import mock_client
from tests.test_db_current import fixtures, run_fpl

pytestmark = pytest.mark.db

HEADER = "Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,HTHG,HTAG,FTR,B365H,B365D,B365A\n"


def csv(*rows):
    return (HEADER + "".join(r + "\n" for r in rows)).encode()


GOOD = csv("E0,22/08/2026,15:00,Arsenal,Chelsea,2,1,1,0,H,1.8,3.6,4.5",
           "E0,19/09/2026,15:00,Chelsea,Arsenal,1,1,0,0,D,2.5,3.2,2.9",
           "E0,10/10/2026,15:00,Everton,Arsenal,0,3,0,1,A,5.0,4.0,1.6")


def run_confirm(conn, comp, registry, body):
    client = mock_client({fduk.season_path("2026-27"): lambda req: __import__("httpx").Response(
        200, content=body)}, provider=fduk.PROVIDER)
    client.base_url = fduk.BASE_URL
    return confirm_results(conn, client, comp, registry, "2026-27", log=lambda s: None)


def snapshot_fixtures(conn):
    return conn.execute("select id, status, kickoff_utc, home_goals, away_goals, "
                        "home_goals_ht, updated_at from soren.fixtures order by id").fetchall()


def test_confirmations_are_observations_only(conn, comp, registry):
    run_fpl(conn, comp, registry, fixtures())
    before = snapshot_fixtures(conn)
    s = run_confirm(conn, comp, registry, GOOD)
    assert s["results"] == 3 and s["matched"] == 3 and s["disagreements"] == 0
    assert s["cross_check_fpl"]["agree"] == 3
    assert snapshot_fixtures(conn) == before            # fixture rows untouched
    assert confirmed_from_db(conn, "en.1") == 3
    # odds are never stored
    payload = conn.execute("select payload from soren.source_snapshots "
                           "where provider='football_data_uk'").fetchone()["payload"]
    assert "B365H" not in payload["rows"][0] and payload["rows"][0]["FTHG"] == "2"
    # same file again: nothing new
    run_confirm(conn, comp, registry, GOOD)
    n = conn.execute("select count(*) n from soren.fixture_observations "
                     "where provider='football_data_uk'").fetchone()["n"]
    assert n == 3


def test_disagreement_is_reported_and_fails_health(conn, comp, registry):
    run_fpl(conn, comp, registry, fixtures())
    bad = csv("E0,22/08/2026,15:00,Arsenal,Chelsea,3,1,1,0,H,1,1,1")
    s = run_confirm(conn, comp, registry, bad)
    assert s["disagreements"] == 1
    h = {c.name: c for c in run_health(conn, "en.1", "2026-27", [])}
    assert not h["sources agree"].ok and "'football_data_uk': '3-1'" in h["sources agree"].detail
    # the primary score is NOT changed by the second source
    row = conn.execute("select home_goals from soren.fixtures where home_team_id='arsenal' "
                       "and away_team_id='chelsea'").fetchone()
    assert row["home_goals"] == 2


def test_unknown_fixture_flagged_unknown_team_refused(conn, comp, registry):
    run_fpl(conn, comp, registry, fixtures())
    s = run_confirm(conn, comp, registry, csv("E0,01/11/2026,15:00,Everton,Chelsea,1,0,,,H"))
    assert s["matched"] == 0
    assert conn.execute("select count(*) n from soren.data_quality_issues "
                        "where code='unknown_fixture'").fetchone()["n"] == 1
    with pytest.raises(UnknownTeamError):
        run_confirm(conn, comp, registry, csv("E0,01/11/2026,15:00,Everton,Mystery,1,0,,,H"))


def test_late_confirmation_shows_in_live_report(conn, comp, registry):
    """FPL result resolves first; football-data.co.uk confirms days later. The resolution
    is not touched, but the report now counts the result as confirmed by two sources."""
    run_fpl(conn, comp, registry, fixtures())
    mv = "league-frequency@0.1.0+test"
    conn.execute("insert into soren.model_versions (id,family,version) values "
                 "(%s,'league-frequency','0.1.0')", (mv,))
    fid = conn.execute("select id from soren.fixtures where home_team_id='arsenal' "
                       "and away_team_id='everton'").fetchone()["id"]   # 19 Dec, scheduled
    # The fixture's real date (19 Dec 2026) is now in the past, and the ledger refuses a
    # live forecast after kickoff, so move it ahead while the forecast is stored. The next
    # FPL sync puts the real date back.
    conn.execute("update soren.fixtures set kickoff_utc = now() + interval '1 day' "
                 "where id=%s", (fid,))
    conn.execute("insert into soren.forecasts (fixture_id,model_version_id,kind,"
                 "training_cutoff,p_home,p_draw,p_away) values (%s,%s,'live',now(),"
                 "0.5,0.3,0.2)", (fid, mv))
    fx = fixtures()
    fx[3] = {**fx[3], "finished": True, "team_h_score": 1, "team_a_score": 0}
    run_fpl(conn, comp, registry, fx)
    assert resolve(conn, "en.1", log=lambda s: None)["resolved"] == 1
    md = render_markdown(gather(conn, "en.1"), "en.1", "Europe/London")
    assert "0 confirmed by two independent sources" in md

    run_confirm(conn, comp, registry, csv("E0,19/12/2026,15:00,Arsenal,Everton,1,0,0,0,H"))
    md = render_markdown(gather(conn, "en.1"), "en.1", "Europe/London")
    assert "1 confirmed by two independent sources and 0 so far by one source" in md
    assert "| FPL, football-data.co.uk |" in md
    assert conn.execute("select count(*) n from soren.resolutions").fetchone()["n"] == 1


def test_parse_drops_bad_halftime_and_skips_scoreless_rows(registry):
    rows = fduk.parse_rows(csv("E0,22/08/2026,15:00,Arsenal,Chelsea,1,0,2,0,H",
                               "E0,23/08/2026,,Everton,Arsenal,,,,,").decode())
    p = fduk.parse_season(rows, competition="en.1", season="2026-27", registry=registry,
                          timezone="Europe/London")
    (m,) = p.matches
    assert m.home_goals_ht is None and m.kickoff_utc.hour == 14   # 15:00 BST = 14:00 UTC
    assert {i.code for i in p.issues} == {"halftime_exceeds_fulltime", "no_score"}
