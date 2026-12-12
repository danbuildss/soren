from datetime import UTC, datetime

import pytest

from soren.errors import DataValidationError, UnknownTeamError
from soren.providers.openfootball import parse_season, seasons_between
from soren.records import FixtureStatus, IssueAction
from tests.conftest import AS_OF, m


def parse(matches, season="2026-27", as_of=AS_OF, registry=None):
    from soren.identity import TeamRegistry
    return parse_season({"name": "test", "matches": matches}, competition="en.1", season=season,
                        registry=registry or TeamRegistry.load("en.1"),
                        timezone="Europe/London", as_of=as_of)


def codes(p):
    return {(i.code, i.action) for i in p.issues}


def test_all_observed_score_shapes():
    p = parse([
        m("Arsenal FC", "Chelsea FC", "2026-08-22", {"ft": [2, 1], "ht": [1, 0]}),
        m("Everton FC", "Fulham FC", "2026-08-22", {"ft": [0, 0]}),
        m("Burnley FC", "Brentford FC", "2026-08-22", [0, 0]),
        m("Liverpool FC", "Sunderland AFC", "2027-01-02"),  # future, no score
    ])
    a, b, c, d = p.matches
    assert (a.status, a.home_goals, a.away_goals, a.home_goals_ht) == ("finished", 2, 1, 1)
    assert (b.home_goals, b.away_goals, b.home_goals_ht) == (0, 0, None)
    assert (c.home_goals, c.away_goals) == (0, 0)
    assert d.status is FixtureStatus.SCHEDULED and d.home_goals is None


def test_past_fixture_without_result_is_never_a_result():
    p = parse([m("Arsenal FC", "Chelsea FC", "2026-10-10")])
    (r,) = p.matches
    assert r.status is FixtureStatus.RESULT_UNAVAILABLE
    assert r.home_goals is None and r.away_goals is None
    assert ("results_missing", IssueAction.FLAGGED) in codes(p)


def test_kickoff_converted_to_utc_with_dst():
    p = parse([
        m("Arsenal FC", "Chelsea FC", "2026-08-22", [1, 0], time="15:00"),   # BST
        m("Chelsea FC", "Arsenal FC", "2026-12-26", time="15:00"),          # GMT
    ])
    assert p.matches[0].kickoff_utc == datetime(2026, 8, 22, 14, 0, tzinfo=UTC)
    assert p.matches[1].kickoff_utc == datetime(2026, 12, 26, 15, 0, tzinfo=UTC)


def test_same_day_match_before_kickoff_is_scheduled():
    p = parse([m("Arsenal FC", "Chelsea FC", "2026-12-12", time="15:00")])
    assert p.matches[0].status is FixtureStatus.SCHEDULED  # AS_OF is 12:00 UTC


def test_year_shifted_dates_are_repaired_and_logged():
    p = parse([
        m("Liverpool FC", "Norwich City", "2019-08-09", {"ft": [4, 1]}, rnd="Matchday 1"),
        m("Arsenal FC", "Norwich City", "2019-07-01", {"ft": [4, 0]}, rnd="Matchday 32"),
    ], season="2019-20")
    assert str(p.matches[1].kickoff_date) == "2020-07-01"
    (iss,) = [i for i in p.issues if i.code == "date_year_shift"]
    assert iss.action is IssueAction.REPAIRED
    assert iss.original == {"date": "2019-07-01"} and iss.corrected == {"date": "2020-07-01"}


def test_date_far_before_season_is_rejected_not_repaired():
    p = parse([
        m("Liverpool FC", "Norwich City", "2019-08-09", {"ft": [4, 1]}, rnd="Matchday 1"),
        m("Arsenal FC", "Norwich City", "2017-03-01", {"ft": [4, 0]}, rnd="Matchday 32"),
    ], season="2019-20")
    assert len(p.matches) == 1
    assert ("date_before_season", IssueAction.REJECTED) in codes(p)


def test_halftime_exceeding_fulltime_is_dropped_but_result_kept():
    p = parse([m("Arsenal FC", "Chelsea FC", "2026-08-22", {"ft": [1, 0], "ht": [2, 0]})])
    assert p.matches[0].home_goals == 1 and p.matches[0].home_goals_ht is None
    assert ("ht_exceeds_ft", IssueAction.DROPPED_FIELD) in codes(p)


@pytest.mark.parametrize("bad", [
    {"ft": [1]}, {"ft": ["1", 0]}, {"ft": [1, 0], "et": [2, 0]}, {"xx": [1, 0]},
    "2-1", {"ht": [1, 0]}, [True, 0],
])
def test_malformed_scores_are_rejected(bad):
    p = parse([m("Arsenal FC", "Chelsea FC", "2026-08-22", bad)])
    assert p.matches == []
    assert ("invalid_score", IssueAction.REJECTED) in codes(p)


def test_invalid_date_rejected_and_bad_time_dropped():
    p = parse([
        m("Arsenal FC", "Chelsea FC", "2026-13-40", [1, 0]),
        m("Everton FC", "Fulham FC", "2026-08-22", [1, 0], time="25:99"),
    ])
    assert len(p.matches) == 1 and p.matches[0].kickoff_utc is None
    assert ("invalid_date", IssueAction.REJECTED) in codes(p)
    assert ("invalid_time", IssueAction.DROPPED_FIELD) in codes(p)


def test_unknown_team_stops_parsing():
    with pytest.raises(UnknownTeamError):
        parse([m("Arsenal FC", "Gotham City FC", "2026-08-22", [1, 0])])


def test_duplicate_fixture_stops_parsing():
    with pytest.raises(DataValidationError, match="duplicate"):
        parse([m("Arsenal FC", "Chelsea FC", "2026-08-22", [1, 0]),
               m("Arsenal FC", "Chelsea FC", "2026-09-22", [2, 0])])


def test_aliases_of_same_club_count_as_duplicate():
    with pytest.raises(DataValidationError):
        parse([m("Aston Villa", "Chelsea FC", "2026-08-22", [1, 0]),
               m("Aston Villa FC", "Chelsea FC", "2026-09-22", [2, 0])])


def test_bad_payloads_rejected():
    from soren.identity import TeamRegistry
    reg = TeamRegistry.load("en.1")
    for payload in ({}, {"matches": "x"}, []):
        with pytest.raises(DataValidationError):
            parse_season(payload, competition="en.1", season="2026-27", registry=reg,
                         timezone="Europe/London", as_of=AS_OF)
    with pytest.raises(ValueError):
        parse_season({"matches": []}, competition="en.1", season="2026-27", registry=reg,
                     timezone="Europe/London", as_of=datetime(2026, 1, 1))


def test_incomplete_season_is_flagged():
    p = parse([m("Arsenal FC", "Chelsea FC", "2026-08-22", [1, 0])])
    assert ("incomplete_season", IssueAction.FLAGGED) in codes(p)


def test_parsing_is_deterministic():
    ms = [m("Arsenal FC", "Chelsea FC", "2026-08-22", [1, 0]),
          m("Everton FC", "Fulham FC", "2026-10-10")]
    assert parse(ms) == parse(ms)


def test_seasons_between():
    assert seasons_between("2018-19", "2020-21") == ["2018-19", "2019-20", "2020-21"]
    assert seasons_between("1999-00", "2000-01") == ["1999-00", "2000-01"]
