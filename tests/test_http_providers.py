import httpx
import pytest

from soren.errors import ProviderError
from soren.http import Budget, ProviderClient
from soren.providers import api_football, football_data
from tests.conftest import mock_client


def test_retries_transient_errors_then_succeeds():
    seq = iter([503, 502, 200])
    sleeps = []

    def handler(req):
        s = next(seq)
        return httpx.Response(s, content=b'{"ok": 1}' if s == 200 else b"")

    c = ProviderClient("p", Budget("p", 10), transport=httpx.MockTransport(handler),
                       sleep=sleeps.append, backoff_base=1)
    r = c.get("https://x/y")
    assert r.json() == {"ok": 1}
    assert sleeps == [1, 2]
    assert [rec.status for rec in c.records] == [503, 502, 200]
    assert c.budget.used == 3


def test_rate_limit_honours_retry_after():
    seq = iter([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, content=b"{}")])
    sleeps = []
    c = ProviderClient("p", Budget("p", 10), transport=httpx.MockTransport(lambda r: next(seq)),
                       sleep=sleeps.append)
    c.get("https://x/y")
    assert sleeps == [7.0]


def test_auth_failure_is_not_retried():
    c = mock_client({"/y": 401})
    with pytest.raises(ProviderError) as e:
        c.get("https://x/y")
    assert e.value.kind == "auth" and len(c.calls) == 1


def test_not_found_is_not_retried():
    c = mock_client({})
    with pytest.raises(ProviderError) as e:
        c.get("https://x/missing")
    assert e.value.kind == "http" and e.value.status == 404 and len(c.calls) == 1


def test_timeouts_exhaust_attempts_with_typed_error():
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)

    c = ProviderClient("p", Budget("p", 10), transport=httpx.MockTransport(handler),
                       sleep=lambda s: None, max_attempts=3)
    with pytest.raises(ProviderError) as e:
        c.get("https://x/y")
    assert e.value.kind == "timeout"
    assert [r.error_kind for r in c.records] == ["timeout"] * 3


def test_network_error_typed():
    def handler(req):
        raise httpx.ConnectError("refused", request=req)

    c = ProviderClient("p", Budget("p", 10), transport=httpx.MockTransport(handler),
                       sleep=lambda s: None, max_attempts=2)
    with pytest.raises(ProviderError) as e:
        c.get("https://x/y")
    assert e.value.kind == "network"


def test_budget_is_a_hard_stop():
    c = mock_client({"/y": {"a": 1}}, budget=2)
    c.get("https://x/y")
    c.get("https://x/y")
    with pytest.raises(ProviderError) as e:
        c.get("https://x/y")
    assert e.value.kind == "budget_exhausted"
    assert len(c.calls) == 2  # third call never left the process


def test_budget_counts_retries():
    c = mock_client({"/y": 503}, budget=3, max_attempts=10)
    with pytest.raises(ProviderError) as e:
        c.get("https://x/y")
    assert e.value.kind == "budget_exhausted" and len(c.calls) == 3


def test_cache_hit_does_not_spend_budget(tmp_path):
    c = mock_client({"/y": {"a": 1}}, budget=1, cache_dir=tmp_path, cache_ttl_seconds=60)
    first = c.get("https://x/y")
    second = c.get("https://x/y")
    assert second.from_cache and second.body == first.body and second.sha256 == first.sha256
    assert c.budget.used == 1 and len(c.calls) == 1


def test_non_json_body_is_parse_error():
    c = ProviderClient("p", Budget("p", 2),
                       transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"<h")))
    with pytest.raises(ProviderError) as e:
        c.get("https://x/y").json()
    assert e.value.kind == "parse"


def test_api_football_errors_inside_http_200():
    c = mock_client({"/status": {"errors": {"token": "Error/Missing application key."},
                                 "response": []}}, provider="api_football")
    c.base_url = api_football.BASE_URL
    with pytest.raises(ProviderError) as e:
        api_football.check_status(c)
    assert e.value.kind == "auth"


def test_api_football_status_omits_personal_fields():
    payload = {"errors": [], "response": {
        "account": {"firstname": "X", "lastname": "Y", "email": "x@example.com"},
        "subscription": {"plan": "Free", "end": "2027-01-01", "active": True},
        "requests": {"current": 3, "limit_day": 100}}}
    c = mock_client({"/status": payload}, provider="api_football")
    c.base_url = api_football.BASE_URL
    out = api_football.check_status(c)
    assert out == {"plan": "Free", "active": True, "subscription_end": "2027-01-01",
                   "requests_today": 3, "daily_limit": 100}
    assert "x@example.com" not in str(out)


def test_api_football_sends_key_in_header_not_url():
    seen = {}

    def handler(req):
        seen["url"], seen["key"] = str(req.url), req.headers.get("x-apisports-key")
        return httpx.Response(200, content=b'{"errors": [], "response": {}}')

    c = api_football.make_client("SECRET", Budget("api_football", 1),
                                 transport=httpx.MockTransport(handler))
    api_football.check_status(c)
    assert seen["key"] == "SECRET" and "SECRET" not in seen["url"]
    assert all("SECRET" not in r.url for r in c.records)


def test_football_data_competition_check():
    c = mock_client({"/competitions/PL": {"id": 2021, "name": "Premier League",
                                          "currentSeason": {"startDate": "2026-08-21",
                                                            "endDate": "2027-05-30",
                                                            "currentMatchday": 15}}},
                    provider="football_data_org")
    c.base_url = football_data.BASE_URL
    out = football_data.check_competition(c, "PL")
    assert out["competition_id"] == 2021 and out["current_matchday"] == 15


def test_providers_check_treats_missing_optional_source_as_skipped(monkeypatch, capsys):
    import json as _json

    from soren import cli
    from soren.config import get_settings

    monkeypatch.setenv("API_FOOTBALL_KEY", "k")
    monkeypatch.delenv("FOOTBALL_DATA_ORG_TOKEN", raising=False)
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "ProviderClient", lambda *a, **k: None)
    from soren.providers import api_football
    from soren.providers import openfootball as of

    monkeypatch.setattr(of, "fetch_season", lambda *a: type("R", (), {
        "url": "u", "body": b"{}", "json": lambda self: {"matches": []}})())
    monkeypatch.setattr(api_football, "make_client", lambda *a, **k: None)
    from soren.providers import fpl as _fpl
    monkeypatch.setattr(_fpl, "make_client", lambda *a, **k: None)
    monkeypatch.setattr(_fpl, "check", lambda c: {"teams": 20})
    monkeypatch.setattr(api_football, "check_status", lambda c: {"plan": "Free"})
    monkeypatch.setattr(api_football, "check_season_access", lambda *a: {"season_access": True})
    from soren.providers import football_data_uk as fduk

    def unreachable(*a, **k):
        raise ProviderError("football_data_uk", "network", "unreachable")
    monkeypatch.setattr(fduk, "check", unreachable)
    try:
        code = cli.main(["providers", "check"])
    finally:
        get_settings.cache_clear()
    out = _json.loads(capsys.readouterr().out)
    assert code == 0
    assert out["football_data_org"]["ok"] is None and out["api_football"]["ok"] is True
    # a candidate source that fails is reported, but does not fail the whole check
    assert out["football_data_uk"]["ok"] is None and "unreachable" in out["football_data_uk"]["error"]


LEAGUE_PAYLOAD = {"errors": [], "response": [{
    "league": {"id": 39, "name": "Premier League"},
    "seasons": [{"year": 2025, "current": False},
                {"year": 2026, "current": True, "start": "2026-08-21", "end": "2027-05-30",
                 "coverage": {"fixtures": {"events": True, "lineups": True,
                                           "statistics_fixtures": True},
                              "standings": True, "injuries": True, "odds": True}}]}]}


def test_season_access_reports_fixtures():
    c = mock_client({"/leagues?id=39&current=true": LEAGUE_PAYLOAD,
                     "/fixtures?league=39&season=2026&date=2026-12-12": {
                         "errors": [], "response": [
                             {"fixture": {"status": {"short": "NS"}}},
                             {"fixture": {"status": {"short": "FT"}}}]}},
                    provider="api_football")
    c.base_url = api_football.BASE_URL
    out = api_football.check_season_access(c, 39, "2026-12-12")
    assert out["current_season"] == 2026 and out["season_access"] is True
    assert out["fixtures_on_date"] == {"date": "2026-12-12", "count": 2, "statuses": ["FT", "NS"]}
    assert out["coverage"]["injuries"] is True


def test_season_access_refused_by_plan_is_reported_not_raised():
    c = mock_client({"/leagues?id=39&current=true": LEAGUE_PAYLOAD,
                     "/fixtures?league=39&season=2026&date=2026-12-12": {
                         "errors": {"plan": "Free plans do not have access to this season, try from 2022 to 2024."},
                         "response": []}},
                    provider="api_football")
    c.base_url = api_football.BASE_URL
    out = api_football.check_season_access(c, 39, "2026-12-12")
    assert out["season_access"] is False and "Free plans" in out["season_access_error"]


def test_providers_check_reports_unused_season_without_failing(monkeypatch, capsys):
    from soren import cli
    from soren.config import get_settings
    from soren.providers import api_football
    from soren.providers import openfootball as of

    monkeypatch.setenv("API_FOOTBALL_KEY", "k")
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "ProviderClient", lambda *a, **k: None)
    monkeypatch.setattr(of, "fetch_season", lambda *a: type("R", (), {
        "url": "u", "body": b"{}", "json": lambda self: {"matches": []}})())
    monkeypatch.setattr(api_football, "make_client", lambda *a, **k: None)
    from soren.providers import fpl as _fpl
    monkeypatch.setattr(_fpl, "make_client", lambda *a, **k: None)
    monkeypatch.setattr(_fpl, "check", lambda c: {"teams": 20})
    monkeypatch.setattr(api_football, "check_status", lambda c: {"plan": "Free"})
    monkeypatch.setattr(api_football, "check_season_access",
                        lambda *a: {"season_access": False, "season_access_error": "plan"})
    from soren.providers import football_data_uk as fduk
    monkeypatch.setattr(fduk, "check", lambda *a, **k: {"results": 140})
    try:
        assert cli.main(["providers", "check"]) == 0
    finally:
        get_settings.cache_clear()
    import json as _json
    out = _json.loads(capsys.readouterr().out)
    assert out["api_football_season"]["ok"] is None and "D-010" in out["api_football_season"]["note"]


def test_fpl_check_summarises_season():
    from soren.providers import fpl

    boot = {"teams": [{"id": 1, "name": "Arsenal"}, {"id": 2, "name": "Chelsea"}],
            "events": [{"deadline_time": "2026-08-21T17:30:00Z"}]}
    fixtures = [
        {"event": 1, "finished": True, "team_h": 1, "team_a": 2, "team_h_score": 2,
         "team_a_score": 1, "kickoff_time": "2026-08-22T14:00:00Z"},
        {"event": 16, "finished": False, "team_h": 2, "team_a": 1, "team_h_score": None,
         "team_a_score": None, "kickoff_time": "2026-12-19T15:00:00Z"},
        {"event": None, "finished": False, "team_h": 1, "team_a": 2, "kickoff_time": None},
    ]
    c = mock_client({"/bootstrap-static/": boot, "/fixtures/": fixtures}, provider="fpl")
    c.base_url = fpl.BASE_URL
    out = fpl.check(c)
    assert out["teams"] == 2 and out["fixtures"] == 3 and out["finished_with_score"] == 1
    assert out["last_finished_gameweek"] == 1 and out["without_kickoff_time"] == 1
    assert out["next_kickoff"] == "2026-12-19T15:00:00Z"


def test_fpl_unexpected_shape_is_parse_error():
    from soren.providers import fpl

    c = mock_client({"/bootstrap-static/": {"oops": 1}, "/fixtures/": []}, provider="fpl")
    c.base_url = fpl.BASE_URL
    with pytest.raises(ProviderError) as e:
        fpl.check(c)
    assert e.value.kind == "parse"


# ------------------------------------------------- football-data.co.uk (D-009 probe)
def test_football_data_uk_probe_reads_csv_and_reports_unmapped_names(registry):
    from soren.http import Budget, ProviderClient
    from soren.providers import football_data_uk as fduk

    csv_text = ("﻿Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR\n"
                "E0,22/08/2026,15:00,Arsenal,Chelsea,2,1,H\n"
                "E0,19/09/2026,15:00,Chelsea,Arsenal,1,1,D\n"
                "E0,20/12/2026,15:00,Arsenal,Mystery FC,,,\n"
                ",,,,,,,\n")
    assert fduk.season_path("2026-27") == "/mmz4281/2627/E0.csv"
    import httpx
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, content=csv_text.encode())

    client = ProviderClient(fduk.PROVIDER, Budget(fduk.PROVIDER, 1), base_url=fduk.BASE_URL,
                            transport=httpx.MockTransport(handler), sleep=lambda s: None)
    r = fduk.check("2026-27", registry, client=client)
    assert seen == ["https://www.football-data.co.uk/mmz4281/2627/E0.csv"]
    assert r["results"] == 2 and r["teams"] == 3
    assert r["latest_result_date"] == "2026-12-20"
    # no aliases are guessed: every name is reported until observed and mapped by hand
    assert set(r["unmapped_team_names"]) == {"Arsenal", "Chelsea", "Mystery FC"}


def test_football_data_uk_rejects_unexpected_columns():
    from soren.errors import ProviderError
    from soren.providers import football_data_uk as fduk

    with pytest.raises(ProviderError):
        fduk.parse_rows("Div,Date,Home,Away\nE0,01/01/2027,A,B\n")
