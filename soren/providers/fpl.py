"""Fantasy Premier League (FPL) public data feed — free, no key, current EPL season only.

Endpoints (public, undocumented but widely used; it is the official Premier League's
Fantasy game backend):
  /api/bootstrap-static/  -> teams (id, name, short_name), gameweeks ("events")
  /api/fixtures/          -> all season fixtures: kickoff_time (UTC), team_h/team_a ids,
                             team_h_score/team_a_score, finished, event (gameweek)
Caveats: no formal API contract (shape can change; everything is validated), terms to be
re-checked before any commercial use, team ids are per-season.
"""

from __future__ import annotations

from soren.errors import ProviderError
from soren.http import Budget, ProviderClient

PROVIDER = "fpl"
BASE_URL = "https://fantasy.premierleague.com/api"


def make_client(budget: Budget, **kw) -> ProviderClient:
    return ProviderClient(PROVIDER, budget, base_url=BASE_URL, **kw)


def check(client: ProviderClient) -> dict:
    boot = client.get("/bootstrap-static/").json()
    fixtures = client.get("/fixtures/").json()
    if not isinstance(boot, dict) or not isinstance(boot.get("teams"), list):
        raise ProviderError(PROVIDER, "parse", "/bootstrap-static/: no teams list")
    if not isinstance(fixtures, list):
        raise ProviderError(PROVIDER, "parse", "/fixtures/: expected a list")
    teams = {t.get("id"): t.get("name") for t in boot["teams"]}
    finished = [f for f in fixtures if f.get("finished")]
    scored = [f for f in finished
              if isinstance(f.get("team_h_score"), int) and isinstance(f.get("team_a_score"), int)]
    upcoming = sorted((f for f in fixtures if not f.get("finished") and f.get("kickoff_time")),
                      key=lambda f: f["kickoff_time"])
    events = boot.get("events") or []
    return {
        "teams": len(teams),
        "team_names": sorted(n for n in teams.values() if n),
        "fixtures": len(fixtures),
        "finished": len(finished),
        "finished_with_score": len(scored),
        "without_kickoff_time": sum(1 for f in fixtures if not f.get("kickoff_time")),
        "last_finished_gameweek": max((f.get("event") or 0 for f in finished), default=None),
        "next_kickoff": upcoming[0]["kickoff_time"] if upcoming else None,
        "season_first_deadline": events[0].get("deadline_time") if events else None,
    }
