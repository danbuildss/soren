"""Football-Data.org v4 adapter — Phase 1b: access verification only.

Docs: https://www.football-data.org/documentation/quickstart  Auth: ``X-Auth-Token``.
Free tier: 10 requests/minute. Used as an independent fixture/result verifier.
"""

from __future__ import annotations

from soren.errors import ProviderError
from soren.http import Budget, ProviderClient

PROVIDER = "football_data_org"
BASE_URL = "https://api.football-data.org/v4"


def make_client(token: str, budget: Budget, **kw) -> ProviderClient:
    return ProviderClient(PROVIDER, budget, base_url=BASE_URL,
                          headers={"X-Auth-Token": token}, **kw)


def check_competition(client: ProviderClient, code: str) -> dict:
    data = client.get(f"/competitions/{code}").json()
    if not isinstance(data, dict) or "id" not in data:
        raise ProviderError(PROVIDER, "parse", f"/competitions/{code}: unexpected payload")
    season = data.get("currentSeason") or {}
    return {
        "competition_id": data.get("id"),
        "name": data.get("name"),
        "current_season": f"{season.get('startDate')} .. {season.get('endDate')}",
        "current_matchday": season.get("currentMatchday"),
    }
