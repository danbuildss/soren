from datetime import UTC, datetime

import pytest

from soren.errors import DataValidationError, UnknownTeamError
from soren.providers import fpl
from soren.records import FixtureStatus, IssueAction
from tests.conftest import AS_OF

TEAMS = [{"id": 1, "name": "Arsenal"}, {"id": 2, "name": "Chelsea"},
         {"id": 3, "name": "Spurs"}, {"id": 4, "name": "Nott'm Forest"}]


def fx(i, h, a, kickoff, finished=False, hs=None, as_=None, event=1):
    return {"id": i, "event": event, "team_h": h, "team_a": a, "kickoff_time": kickoff,
            "finished": finished, "team_h_score": hs, "team_a_score": as_}


def parse(fixtures, teams=TEAMS, as_of=AS_OF, season="2026-27"):
    from soren.identity import TeamRegistry
    return fpl.parse_fixtures(teams, fixtures, competition="en.1", season=season,
                              registry=TeamRegistry.load("en.1"), timezone="Europe/London",
                              as_of=as_of)


def codes(p):
    return {(i.code, i.action) for i in p.issues}


def test_finished_scheduled_and_kickoff_conversion():
    p = parse([fx(1, 1, 2, "2026-08-22T14:00:00Z", True, 2, 1),
               fx(2, 3, 4, "2026-12-19T15:00:00Z", event=16)])
    a, b = p.matches
    assert (a.home_team_id, a.away_team_id, a.status, a.home_goals) == (
        "arsenal", "chelsea", FixtureStatus.FINISHED, 2)
    assert str(a.kickoff_date) == "2026-08-22" and a.kickoff_local_time.hour == 15  # BST
    assert b.status is FixtureStatus.SCHEDULED and b.round == "Matchday 16"
    assert b.home_team_id == "tottenham-hotspur" and b.away_team_id == "nottingham-forest"


def test_live_or_provisional_scores_are_not_results():
    p = parse([fx(1, 1, 2, "2026-12-12T11:00:00Z", False, 1, 0)])
    (r,) = p.matches
    assert r.status is FixtureStatus.RESULT_UNAVAILABLE and r.home_goals is None


def prov(i, h, a, kickoff, hs, as_, minutes=90):
    f = fx(i, h, a, kickoff, False, hs, as_)
    f.update(finished_provisional=True, minutes=minutes, started=True)
    return f


def test_provisional_score_used_after_six_hours_and_flagged():
    # D-022. AS_OF is 2026-12-12 12:00 UTC.
    p = parse([prov(1, 1, 2, "2026-12-12T05:00:00Z", 3, 3),   # 7h ago: used
               prov(2, 3, 4, "2026-12-12T07:00:00Z", 1, 0),   # 5h ago: still waiting
               prov(3, 2, 3, "2026-12-11T15:00:00Z", 2, 0, minutes=45)])  # not full time
    a, b, c = p.matches
    assert (a.status, a.home_goals, a.away_goals) == (FixtureStatus.FINISHED, 3, 3)
    assert b.status is FixtureStatus.RESULT_UNAVAILABLE and b.home_goals is None
    assert c.status is FixtureStatus.RESULT_UNAVAILABLE
    flagged = [i for i in p.issues if i.code == "provisional_result_used"]
    assert len(flagged) == 1 and "D-022" in flagged[0].detail


def test_finished_without_score_is_flagged_not_invented():
    p = parse([fx(1, 1, 2, "2026-08-22T14:00:00Z", True, None, None)])
    assert p.matches[0].status is FixtureStatus.RESULT_UNAVAILABLE
    assert ("finished_without_score", IssueAction.FLAGGED) in codes(p)


def test_postponed_without_kickoff_is_flagged_and_skipped():
    p = parse([fx(1, 1, 2, None, event=None)])
    assert p.matches == [] and ("no_kickoff_time", IssueAction.FLAGGED) in codes(p)


def test_long_overdue_results_flagged():
    p = parse([fx(1, 1, 2, "2026-12-01T15:00:00Z")])
    assert ("results_missing", IssueAction.FLAGGED) in codes(p)
    detail = next(i.detail for i in p.issues if i.code == "results_missing")
    # the log says which match FPL has not finalised, and what FPL reports about it
    assert " v " in detail and "finished_provisional=" in detail and "started=" in detail


def test_season_rollover_is_detected():
    with pytest.raises(DataValidationError, match="outside season"):
        parse([fx(1, 1, 2, "2027-08-20T19:00:00Z")])


def test_unknown_team_and_unknown_id():
    with pytest.raises(UnknownTeamError):
        parse([], teams=[{"id": 9, "name": "Man United FC"}])
    with pytest.raises(DataValidationError, match="unknown team id"):
        parse([fx(1, 1, 99, "2026-08-22T14:00:00Z")])


def test_duplicate_and_bad_kickoff():
    with pytest.raises(DataValidationError, match="duplicate"):
        parse([fx(1, 1, 2, "2026-08-22T14:00:00Z"), fx(2, 1, 2, "2026-09-22T14:00:00Z")])
    p = parse([fx(1, 1, 2, "yesterday")])
    assert ("invalid_kickoff", IssueAction.REJECTED) in codes(p)


def test_teams_subset_validates():
    assert fpl.teams_subset({"teams": [{"id": 1, "name": "Arsenal", "x": 1}]}) == [
        {"id": 1, "name": "Arsenal", "short_name": None}]
    for bad in ({}, {"teams": [{"id": "1", "name": "A"}]}, {"teams": [{"id": 1}]}):
        with pytest.raises(DataValidationError):
            fpl.teams_subset(bad)


def test_every_current_fpl_name_is_mapped():
    """Names observed in the live FPL feed on 2026-12-12 (providers-check run)."""
    from soren.identity import TeamRegistry
    reg = TeamRegistry.load("en.1")
    observed = ["Arsenal", "Aston Villa", "Bournemouth", "Brentford", "Brighton", "Chelsea",
                "Coventry City", "Crystal Palace", "Everton", "Fulham", "Hull City",
                "Ipswich Town", "Leeds", "Liverpool", "Man City", "Man Utd", "Newcastle",
                "Nott'm Forest", "Spurs", "Sunderland"]
    assert len({reg.resolve("fpl", n) for n in observed}) == 20


def test_naive_as_of_rejected():
    with pytest.raises(ValueError):
        parse([], as_of=datetime(2026, 12, 12))
    assert parse([], as_of=datetime(2026, 12, 12, tzinfo=UTC)).matches == []
