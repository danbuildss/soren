"""Second-source confirmation of results from football-data.co.uk (D-009)."""

from __future__ import annotations

from collections.abc import Callable

import psycopg

from soren.config import Competition
from soren.db import repository as repo
from soren.http import ProviderClient
from soren.identity import TeamRegistry
from soren.providers import football_data_uk as fduk


def confirm_results(conn: psycopg.Connection, client: ProviderClient, comp: Competition,
                    registry: TeamRegistry, season: str, *, summary: dict | None = None,
                    log: Callable[[str], None] = print) -> dict:
    summary = summary if summary is not None else {}
    resp = client.get(fduk.season_path(season))
    rows = fduk.parse_rows(fduk.decode(resp.body))
    parsed = fduk.parse_season(rows, competition=comp.code, season=season, registry=registry,
                               timezone=comp.timezone)
    with conn.transaction():
        repo.sync_reference(conn, comp, registry)
        snap = repo.store_snapshot(conn, fduk.PROVIDER, f"results:{comp.code}:{season}", resp,
                                   {"format": "csv", "rows": fduk.kept_rows(rows)})
        sid = repo.season_id(conn, comp.code, season)
        stored, extra = repo.record_observations(conn, parsed.matches, sid, snap)
        repo.record_issues(conn, parsed.issues + extra, snap)
    check = repo.cross_check_results(conn, comp.code, season, "fpl", fduk.PROVIDER)
    disagree = repo.source_disagreements(conn, comp.code, season)
    summary.update({"season": season, "snapshot_id": snap, "results": len(parsed.matches),
                    "matched": stored, "issues": len(parsed.issues) + len(extra),
                    "cross_check_fpl": check, "disagreements": len(disagree)})
    log(f"{season}: {len(parsed.matches)} results from football-data.co.uk, "
        f"{stored} matched to fixtures, {len(parsed.issues) + len(extra)} data-quality issues")
    log(f"cross-check FPL vs football-data.co.uk: {check['compared']} compared, "
        f"{check['agree']} agree, {len(check['disagree'])} disagree")
    for d in disagree:
        log(f"  DISAGREE {d['home_team_id']} v {d['away_team_id']} {d['kickoff_date']}: "
            f"{dict(d['scores'])}")
    return summary
