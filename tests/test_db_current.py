import pytest

from soren.jobs.ingest_current import ingest_current
from soren.jobs.ingest_history import ingest_history
from soren.providers import fpl
from soren.providers.openfootball import season_url
from tests.conftest import AS_OF, m, mock_client

pytestmark = pytest.mark.db

BOOT = {"teams": [{"id": 1, "name": "Arsenal"}, {"id": 2, "name": "Chelsea"},
                  {"id": 3, "name": "Everton"}], "elements": [{"big": "player data"}]}
OF_SEASON = {"name": "t", "matches": [
    m("Arsenal FC", "Chelsea FC", "2026-08-22", [2, 1], rnd="Matchday 1"),
    m("Chelsea FC", "Arsenal FC", "2026-09-19", [1, 1], rnd="Matchday 5"),
    m("Everton FC", "Arsenal FC", "2026-10-10"),  # missing at OpenFootball
]}


def fixtures(chelsea_score=(1, 1)):
    return [
        {"id": 10, "event": 1, "team_h": 1, "team_a": 2, "kickoff_time": "2026-08-22T14:00:00Z",
         "finished": True, "team_h_score": 2, "team_a_score": 1},
        {"id": 11, "event": 5, "team_h": 2, "team_a": 1, "kickoff_time": "2026-09-19T14:00:00Z",
         "finished": True, "team_h_score": chelsea_score[0], "team_a_score": chelsea_score[1]},
        {"id": 12, "event": 8, "team_h": 3, "team_a": 1, "kickoff_time": "2026-10-10T14:00:00Z",
         "finished": True, "team_h_score": 0, "team_a_score": 3},
        {"id": 13, "event": 16, "team_h": 1, "team_a": 3, "kickoff_time": "2026-12-19T15:00:00Z",
         "finished": False, "team_h_score": None, "team_a_score": None},
    ]


def run_fpl(conn, comp, registry, fx):
    client = mock_client({"/bootstrap-static/": BOOT, "/fixtures/": fx}, provider="fpl")
    client.base_url = fpl.BASE_URL
    return ingest_current(conn, client, comp, registry, "2026-27", as_of=AS_OF,
                          log=lambda s: None)


def test_fpl_fills_missing_results_and_cross_checks(conn, comp, registry):
    ingest_history(conn, mock_client({season_url("2026-27", "en.1"): OF_SEASON}), comp, registry,
                   ["2026-27"], as_of=AS_OF, log=lambda s: None)
    s = run_fpl(conn, comp, registry, fixtures())
    assert s["changes"] == {"unchanged": 2, "updated": 1, "inserted": 1}  # new result + fixture
    rows = {(r["h"], r["a"]): r for r in conn.execute(
        "select home_team_id h, away_team_id a, status, home_goals, away_goals, kickoff_utc "
        "from soren.fixtures").fetchall()}
    assert rows[("everton", "arsenal")]["status"] == "finished"
    assert (rows[("everton", "arsenal")]["home_goals"], rows[("everton", "arsenal")]["away_goals"]) == (0, 3)
    assert rows[("arsenal", "everton")]["status"] == "scheduled"
    assert s["cross_check"] == {"providers": ["fpl", "openfootball"], "compared": 2,
                                "agree": 2, "disagree": []}


def test_cross_check_reports_disagreement_and_flags_score_change(conn, comp, registry):
    ingest_history(conn, mock_client({season_url("2026-27", "en.1"): OF_SEASON}), comp, registry,
                   ["2026-27"], as_of=AS_OF, log=lambda s: None)
    s = run_fpl(conn, comp, registry, fixtures(chelsea_score=(2, 1)))
    assert s["cross_check"]["compared"] == 2 and s["cross_check"]["agree"] == 1
    (d,) = s["cross_check"]["disagree"]
    assert d["fpl"] == "2-1" and d["openfootball"] == "1-1"
    assert conn.execute("select count(*) n from soren.data_quality_issues "
                        "where code='score_changed'").fetchone()["n"] == 1


def test_fpl_sync_is_idempotent_and_stores_only_team_subset(conn, comp, registry):
    run_fpl(conn, comp, registry, fixtures())
    s = run_fpl(conn, comp, registry, fixtures())
    assert s["changes"] == {"unchanged": 4}
    snaps = conn.execute("select resource, retrieval_count, payload from soren.source_snapshots "
                         "order by resource").fetchall()
    assert [(r["resource"], r["retrieval_count"]) for r in snaps] == [
        ("fixtures:en.1:2026-27", 2), ("teams:en.1:2026-27", 2)]
    assert "elements" not in str(snaps[1]["payload"])


def test_provider_without_halftime_never_erases_it(conn, comp, registry):
    season = {"name": "t", "matches": [
        m("Arsenal FC", "Chelsea FC", "2026-08-22", {"ft": [2, 1], "ht": [1, 0]}, rnd="Matchday 1")]}
    ingest_history(conn, mock_client({season_url("2026-27", "en.1"): season}), comp, registry,
                   ["2026-27"], as_of=AS_OF, log=lambda s: None)
    run_fpl(conn, comp, registry, fixtures()[:1])
    r = conn.execute("select home_goals_ht, away_goals_ht from soren.fixtures").fetchone()
    assert (r["home_goals_ht"], r["away_goals_ht"]) == (1, 0)


def test_erased_halftime_is_restored_from_observations(conn, comp, registry):
    from soren.db.repository import confirmed_results, restore_halftime
    season = {"name": "t", "matches": [
        m("Arsenal FC", "Chelsea FC", "2026-08-22", {"ft": [2, 1], "ht": [1, 0]}, rnd="Matchday 1")]}
    ingest_history(conn, mock_client({season_url("2026-27", "en.1"): season}), comp, registry,
                   ["2026-27"], as_of=AS_OF, log=lambda s: None)
    run_fpl(conn, comp, registry, fixtures()[:1])
    conn.execute("update soren.fixtures set home_goals_ht=null, away_goals_ht=null")  # simulate old bug
    assert restore_halftime(conn, "en.1", "2026-27") == 1
    assert restore_halftime(conn, "en.1", "2026-27") == 0  # idempotent
    assert confirmed_results(conn, "en.1") == 1


def test_postponed_fixture_is_marked_and_comes_back_when_rescheduled(conn, comp, registry):
    run_fpl(conn, comp, registry, fixtures())
    fx = fixtures()
    fx[3] = {**fx[3], "kickoff_time": None, "event": None}   # FPL: postponed, no date yet
    s = run_fpl(conn, comp, registry, fx)
    assert s["marked_postponed"] == 1
    def st():
        return conn.execute("select status from soren.fixtures where home_team_id='arsenal' "
                            "and away_team_id='everton'").fetchone()["status"]
    assert st() == "postponed"
    assert run_fpl(conn, comp, registry, fx)["marked_postponed"] == 0   # already marked
    fx[3] = {**fx[3], "kickoff_time": "2027-02-10T19:30:00Z", "event": 25}
    run_fpl(conn, comp, registry, fx)
    assert st() == "scheduled"
