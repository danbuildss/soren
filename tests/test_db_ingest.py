import pytest

from soren.errors import UnknownTeamError
from soren.jobs.ingest_history import ingest_history
from soren.providers.openfootball import season_url
from tests.conftest import AS_OF, m, mock_client

pytestmark = pytest.mark.db

S1 = {"name": "t", "matches": [
    m("Arsenal FC", "Chelsea FC", "2025-08-16", {"ft": [2, 1], "ht": [1, 1]}, rnd="Matchday 1"),
    m("Chelsea FC", "Arsenal FC", "2026-01-10", [0, 0]),
]}
S2 = {"name": "t", "matches": [
    m("Arsenal FC", "Chelsea FC", "2026-08-22", [1, 0], rnd="Matchday 1"),
    m("Chelsea FC", "Arsenal FC", "2026-10-10"),          # passed, no result
    m("Everton FC", "Fulham FC", "2027-01-02"),           # future
]}


def run(conn, comp, registry, routes, seasons=("2025-26", "2026-27"), log=lambda s: None):
    client = mock_client(routes)
    return ingest_history(conn, client, comp, registry, list(seasons), as_of=AS_OF, log=log)


def routes(s1=S1, s2=S2):
    return {season_url("2025-26", "en.1"): s1, season_url("2026-27", "en.1"): s2}


def fixtures(conn):
    return conn.execute(
        "select f.home_team_id h, f.away_team_id a, f.status, f.home_goals hg, f.away_goals ag, "
        "s.label from soren.fixtures f join soren.seasons s on s.id=f.season_id "
        "order by s.label, f.kickoff_date").fetchall()


def test_ingest_stores_fixtures_snapshots_and_mappings(conn, comp, registry):
    summary = run(conn, comp, registry, routes())
    rows = fixtures(conn)
    assert len(rows) == 5
    assert [(r["status"], r["hg"], r["ag"]) for r in rows] == [
        ("finished", 2, 1), ("finished", 0, 0), ("finished", 1, 0),
        ("result_unavailable", None, None), ("scheduled", None, None)]
    snap = conn.execute("select count(*) n, min(byte_size) b from soren.source_snapshots").fetchone()
    assert snap["n"] == 2 and snap["b"] > 0
    assert conn.execute("select canonical_id from soren.provider_mappings where provider="
                        "'openfootball' and provider_value='Aston Villa'").fetchone()[
        "canonical_id"] == "aston-villa"
    assert summary["seasons"]["2026-27"]["status"]["result_unavailable"] == 1


def test_reingest_is_idempotent(conn, comp, registry):
    run(conn, comp, registry, routes())
    summary = run(conn, comp, registry, routes())
    assert summary["seasons"]["2025-26"]["changes"] == {"unchanged": 2}
    assert len(fixtures(conn)) == 5
    s = conn.execute("select count(*) n, sum(retrieval_count) r from soren.source_snapshots").fetchone()
    assert (s["n"], s["r"]) == (2, 4)
    assert conn.execute("select count(*) n from soren.fixture_observations").fetchone()["n"] == 5
    assert conn.execute("select count(*) n from soren.data_quality_issues").fetchone()["n"] == \
        len({(i["code"], i["provider_key"]) for i in conn.execute(
            "select code, provider_key from soren.data_quality_issues").fetchall()})


def test_new_result_updates_fixture_and_keeps_history(conn, comp, registry):
    run(conn, comp, registry, routes())
    s2b = {"name": "t", "matches": [S2["matches"][0],
                                    m("Chelsea FC", "Arsenal FC", "2026-10-10", [3, 3]),
                                    S2["matches"][2]]}
    summary = run(conn, comp, registry, routes(s2=s2b), seasons=["2026-27"])
    assert summary["seasons"]["2026-27"]["changes"] == {"unchanged": 2, "updated": 1}
    row = [r for r in fixtures(conn) if r["label"] == "2026-27" and r["h"] == "chelsea"][0]
    assert (row["status"], row["hg"], row["ag"]) == ("finished", 3, 3)
    obs = conn.execute("select count(*) n from soren.fixture_observations o join soren.fixtures f "
                       "on f.id=o.fixture_id where f.home_team_id='chelsea' and "
                       "f.kickoff_date='2026-10-10'").fetchone()
    assert obs["n"] == 2


def test_changed_score_is_flagged(conn, comp, registry):
    run(conn, comp, registry, routes())
    s1b = {"name": "t", "matches": [S1["matches"][0], m("Chelsea FC", "Arsenal FC", "2026-01-10", [1, 0])]}
    run(conn, comp, registry, routes(s1=s1b), seasons=["2025-26"])
    iss = conn.execute("select original, corrected from soren.data_quality_issues "
                       "where code='score_changed'").fetchone()
    assert iss["original"]["ft"] == [0, 0] and iss["corrected"]["ft"] == [1, 0]


def test_result_is_never_downgraded_by_a_stale_snapshot(conn, comp, registry):
    run(conn, comp, registry, routes())
    s1b = {"name": "t", "matches": [S1["matches"][0], m("Chelsea FC", "Arsenal FC", "2026-01-10")]}
    summary = run(conn, comp, registry, routes(s1=s1b), seasons=["2025-26"])
    assert summary["seasons"]["2025-26"]["changes"]["kept_existing_result"] == 1
    row = [r for r in fixtures(conn) if r["label"] == "2025-26" and r["h"] == "chelsea"][0]
    assert (row["status"], row["hg"]) == ("finished", 0)
    assert conn.execute("select count(*) n from soren.data_quality_issues "
                        "where code='result_regressed'").fetchone()["n"] == 1


def test_unknown_team_writes_nothing_for_that_season(conn, comp, registry):
    bad = {"name": "t", "matches": [m("Arsenal FC", "Gotham FC", "2025-08-16", [1, 0])]}
    with pytest.raises(UnknownTeamError):
        run(conn, comp, registry, routes(s1=bad), seasons=["2025-26"])
    assert fixtures(conn) == []


def test_missing_season_reported_and_provider_failure_recorded(conn, comp, registry):
    r = {season_url("2025-26", "en.1"): S1, season_url("2026-27", "en.1"): 503}
    summary = run(conn, comp, registry, r, seasons=["2024-25", "2025-26", "2026-27"])
    assert summary["seasons"]["2024-25"] == {"available": False}
    assert summary["failed"] == ["2026-27"]
    assert len(fixtures(conn)) == 2  # the good season is kept
