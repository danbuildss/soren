"""football-data.co.uk season CSVs — CANDIDATE second results source (D-009). Probe only.

Free, no key, one CSV per league season, e.g.
  https://www.football-data.co.uk/mmz4281/2627/E0.csv   (E0 = Premier League)
Long used in academic football-forecasting work. Columns used: Date (dd/mm/yyyy),
HomeTeam, AwayTeam, FTHG, FTAG. Nothing is stored until Dan chooses a source (D-009).
"""

from __future__ import annotations

import csv
import io
from datetime import datetime

from soren.errors import ProviderError, UnknownTeamError
from soren.http import Budget, ProviderClient
from soren.identity import TeamRegistry

PROVIDER = "football_data_uk"
BASE_URL = "https://www.football-data.co.uk"
REQUIRED = ("Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG")


def season_path(season: str, division: str = "E0") -> str:
    """'2026-27' -> '/mmz4281/2627/E0.csv'."""
    return f"/mmz4281/{season[2:4]}{season[5:7]}/{division}.csv"


def parse_rows(text: str) -> list[dict]:
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        return []
    missing = [c for c in REQUIRED if c not in rows[0]]
    if missing:
        raise ProviderError(PROVIDER, "parse", f"CSV lacks columns: {', '.join(missing)}")
    return [r for r in rows if r.get("HomeTeam")]


def check(season: str, registry: TeamRegistry, budget: Budget | None = None,
          client: ProviderClient | None = None) -> dict:
    client = client or ProviderClient(PROVIDER, budget or Budget(PROVIDER, 2),
                                      base_url=BASE_URL, max_attempts=1)
    resp = client.get(season_path(season))
    try:
        text = resp.body.decode("utf-8")
    except UnicodeDecodeError:
        text = resp.body.decode("latin-1")
    rows = parse_rows(text)
    names = sorted({r["HomeTeam"] for r in rows} | {r["AwayTeam"] for r in rows})
    unmapped = []
    for n in names:
        try:
            registry.resolve(PROVIDER, n)
        except UnknownTeamError:
            unmapped.append(n)
    dates = []
    for r in rows:
        try:
            dates.append(datetime.strptime(r["Date"], "%d/%m/%Y").date())
        except ValueError:
            try:
                dates.append(datetime.strptime(r["Date"], "%d/%m/%y").date())
            except ValueError:
                pass
    scored = [r for r in rows if r["FTHG"].strip().isdigit() and r["FTAG"].strip().isdigit()]
    return {"url": resp.url, "bytes": len(resp.body), "results": len(scored),
            "teams": len(names), "unmapped_team_names": unmapped,
            "latest_result_date": max(dates).isoformat() if dates else None}
