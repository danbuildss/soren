"""API-Football (API-Sports v3) adapter — Phase 1b: access verification only.

Docs: https://www.api-football.com/documentation-v3
Auth: header ``x-apisports-key``. Note: the API reports many errors with HTTP 200 and a
non-empty ``errors`` field, so every response body is checked.
Fixture/injury/lineup endpoints are added in Phase 2 once live payloads are verified.
"""

from __future__ import annotations

from soren.errors import ProviderError
from soren.http import Budget, ProviderClient

PROVIDER = "api_football"
BASE_URL = "https://v3.football.api-sports.io"


def make_client(key: str, budget: Budget, **kw) -> ProviderClient:
    return ProviderClient(PROVIDER, budget, base_url=BASE_URL,
                          headers={"x-apisports-key": key}, **kw)


def checked_json(client: ProviderClient, path: str, params: dict | None = None) -> dict:
    data = client.get(path, params).json()
    if not isinstance(data, dict):
        raise ProviderError(PROVIDER, "parse", f"{path}: expected an object")
    errors = data.get("errors")
    if errors:  # list or dict, non-empty means failure
        text = str(errors)
        kind = "auth" if any(w in text.lower() for w in ("key", "token", "subscription")) else (
            "rate_limited" if "limit" in text.lower() else "http")
        raise ProviderError(PROVIDER, kind, f"{path}: {text[:300]}")
    return data


def check_status(client: ProviderClient) -> dict:
    """Return plan and quota. Personal account fields are deliberately not returned."""
    resp = checked_json(client, "/status").get("response") or {}
    sub = resp.get("subscription") or {}
    req = resp.get("requests") or {}
    return {
        "plan": sub.get("plan"),
        "active": sub.get("active"),
        "subscription_end": sub.get("end"),
        "requests_today": req.get("current"),
        "daily_limit": req.get("limit_day"),
    }


def check_season_access(client: ProviderClient, league_id: int, on_date: str) -> dict:
    """Verify the plan can read the league's current season.

    1) /leagues?id=..&current=true -> current season year and declared coverage flags.
    2) /fixtures?league=..&season=..&date=.. -> whether fixtures are actually returned
       (free plans can be refused per season; the API says so in `errors`).
    """
    leagues = checked_json(client, "/leagues", {"id": league_id, "current": "true"})
    resp = leagues.get("response") or []
    if not resp:
        raise ProviderError(PROVIDER, "parse", f"/leagues: no league with id {league_id}")
    league = resp[0].get("league") or {}
    seasons = [s for s in (resp[0].get("seasons") or []) if s.get("current")]
    if not seasons:
        raise ProviderError(PROVIDER, "parse",
                            f"/leagues: league {league_id} has no current season")
    season = seasons[0]
    cov = season.get("coverage") or {}
    fx_cov = cov.get("fixtures") or {}
    out = {
        "league_name": league.get("name"),
        "current_season": season.get("year"),
        "season_dates": f"{season.get('start')} .. {season.get('end')}",
        "coverage": {
            "fixtures_events": fx_cov.get("events"),
            "lineups": fx_cov.get("lineups"),
            "statistics_fixtures": fx_cov.get("statistics_fixtures"),
            "standings": cov.get("standings"),
            "injuries": cov.get("injuries"),
            "odds": cov.get("odds"),
        },
    }
    try:
        fixtures = checked_json(client, "/fixtures", {
            "league": league_id, "season": season.get("year"), "date": on_date})
    except ProviderError as e:
        out["season_access"] = False
        out["season_access_error"] = str(e)
        return out
    rows = fixtures.get("response") or []
    out["season_access"] = True
    out["fixtures_on_date"] = {"date": on_date, "count": len(rows), "statuses": sorted(
        {(r.get("fixture") or {}).get("status", {}).get("short") for r in rows} - {None})}
    return out
