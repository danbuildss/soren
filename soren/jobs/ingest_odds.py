"""Load bookmaker odds for past and current seasons from football-data.co.uk (D-016).

Odds are an evaluation yardstick only: they are stored in soren.market_odds (append-only)
and never used as a model input. The bookmaker's margin is removed with Shin's method.

Per season: download the CSV once (skipped if odds for that season are already stored),
check every team name against the explicit alias table (an unknown name skips the season
and is reported, never guessed), match each row to the stored fixture by season and
teams, and check that the score agrees before storing the prices.
"""

from __future__ import annotations

from collections.abc import Callable

import psycopg
from penaltyblog.implied import calculate_implied

from soren.config import Competition
from soren.db import repository as repo
from soren.errors import UnknownTeamError
from soren.http import ProviderClient
from soren.identity import TeamRegistry
from soren.providers import football_data_uk as fduk

METHOD = "shin"


def implied(odds: tuple[float, float, float]) -> tuple[float, tuple[float, float, float]]:
    """(margin, probabilities) with the bookmaker margin removed."""
    r = calculate_implied(list(odds), method=METHOD)
    p = [float(x) for x in r.probabilities]
    s = sum(p)
    return float(r.margin), (p[0] / s, p[1] / s, p[2] / s)


def season_loaded(conn, competition: str, season: str) -> bool:
    return conn.execute(
        """select exists (select 1 from soren.market_odds m
                          join soren.fixtures f on f.id=m.fixture_id
                          join soren.seasons s on s.id=f.season_id
                          where f.competition_code=%s and s.label=%s
                            and m.provider=%s) as x""",
        (competition, season, fduk.PROVIDER)).fetchone()["x"]


def ingest_season(conn: psycopg.Connection, client: ProviderClient, comp: Competition,
                  registry: TeamRegistry, season: str, *, current: bool = False,
                  log: Callable[[str], None] = print) -> dict:
    if not current and season_loaded(conn, comp.code, season):
        return {"season": season, "skipped": "already loaded"}
    resp = client.get(fduk.season_path(season))
    rows = fduk.parse_rows(fduk.decode(resp.body))
    unmapped = set()
    for r in rows:
        for side in ("HomeTeam", "AwayTeam"):
            try:
                registry.resolve(fduk.PROVIDER, r[side].strip())
            except UnknownTeamError:
                unmapped.add(r[side].strip())
    if unmapped:
        log(f"{season}: SKIPPED, unknown team names {sorted(unmapped)}")
        return {"season": season, "skipped": "unknown team names",
                "unmapped": sorted(unmapped)}
    cols = fduk.odds_columns(rows)
    counts = {"season": season, "rows": len(rows), "stored": 0, "no_fixture": 0,
              "score_mismatch": 0, "no_odds": 0, "by_source": {}}
    with conn.transaction():
        snap = repo.store_snapshot(
            conn, fduk.PROVIDER, f"odds:{comp.code}:{season}", resp,
            {"format": "csv", "rows": [{k: r.get(k) for k in (*fduk.KEPT, *cols) if k in r}
                                       for r in rows]})
        sid = repo.season_id(conn, comp.code, season)
        for r in rows:
            home = registry.resolve(fduk.PROVIDER, r["HomeTeam"].strip())
            away = registry.resolve(fduk.PROVIDER, r["AwayTeam"].strip())
            fx = conn.execute(
                "select id, home_goals, away_goals from soren.fixtures where season_id=%s "
                "and home_team_id=%s and away_team_id=%s and status='finished'",
                (sid, home, away)).fetchone()
            if fx is None:
                counts["no_fixture"] += 1
                continue
            hg, ag = fduk._goals(r.get("FTHG")), fduk._goals(r.get("FTAG"))
            if (hg, ag) != (fx["home_goals"], fx["away_goals"]):
                counts["score_mismatch"] += 1
                continue
            found = fduk.row_odds(r)
            if not found:
                counts["no_odds"] += 1
                continue
            for source, (timing, odds) in found.items():
                margin, (ph, pd_, pa) = implied(odds)
                cur = conn.execute(
                    """insert into soren.market_odds (fixture_id, provider, source, timing,
                         odds_home, odds_draw, odds_away, margin, method, p_home, p_draw,
                         p_away, snapshot_id)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       on conflict (fixture_id, provider, source) do nothing""",
                    (fx["id"], fduk.PROVIDER, source, timing, *odds, round(margin, 5),
                     METHOD, ph, pd_, pa, snap))
                if cur.rowcount:
                    counts["stored"] += 1
                    counts["by_source"][source] = counts["by_source"].get(source, 0) + 1
    log(f"{season}: {len(rows)} rows, {counts['stored']} prices stored "
        f"{counts['by_source']}; {counts['no_fixture']} without a stored fixture, "
        f"{counts['score_mismatch']} with a different score (not stored), "
        f"{counts['no_odds']} without odds")
    return counts


def ingest_odds(conn, client, comp: Competition, registry: TeamRegistry, seasons: list[str],
                current_season: str, *, summary: dict | None = None,
                log: Callable[[str], None] = print) -> dict:
    summary = summary if summary is not None else {}
    results = [ingest_season(conn, client, comp, registry, s, current=(s == current_season),
                             log=log) for s in seasons]
    summary["seasons"] = results
    unmapped = sorted({n for r in results for n in r.get("unmapped", [])})
    if unmapped:
        summary["failed"] = f"unknown team names: {unmapped}"
    return summary
