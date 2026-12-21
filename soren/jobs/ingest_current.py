"""Current-season sync from the FPL feed (D-011) + cross-check against other providers."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime

import psycopg

from soren.config import Competition
from soren.db import repository as repo
from soren.http import ProviderClient, Response
from soren.identity import TeamRegistry
from soren.jobs.ingest_history import season_summary
from soren.providers import fpl


def ingest_current(conn: psycopg.Connection, client: ProviderClient, comp: Competition,
                   registry: TeamRegistry, season: str, *, as_of: datetime | None = None,
                   summary: dict | None = None, log: Callable[[str], None] = print) -> dict:
    summary = summary if summary is not None else {}
    boot_resp = client.get("/bootstrap-static/")
    fx_resp = client.get("/fixtures/")
    teams = fpl.teams_subset(boot_resp.json())
    fixtures = fx_resp.json()
    as_of = as_of or fx_resp.retrieved_at
    parsed = fpl.parse_fixtures(teams, fixtures, competition=comp.code, season=season,
                                registry=registry, timezone=comp.timezone, as_of=as_of)
    # Keep only the teams part of bootstrap-static (see fpl.teams_subset).
    teams_body = json.dumps(teams, sort_keys=True).encode()
    teams_resp = Response(boot_resp.status, teams_body, boot_resp.headers, boot_resp.url,
                          boot_resp.retrieved_at)
    with conn.transaction():
        repo.sync_reference(conn, comp, registry)
    with conn.transaction():
        repo.store_snapshot(conn, fpl.PROVIDER, f"teams:{comp.code}:{season}", teams_resp, teams)
        snap = repo.store_snapshot(conn, fpl.PROVIDER, f"fixtures:{comp.code}:{season}",
                                   fx_resp, fixtures)
        sid = repo.season_id(conn, comp.code, season)
        changes, extra = repo.upsert_fixtures(conn, parsed.matches, sid, snap)
        repo.record_issues(conn, parsed.issues + extra, snap)
        restored = repo.restore_halftime(conn, comp.code, season)
        postponed = repo.mark_postponed(conn, comp.code, sid, [
            (i.original["home"], i.original["away"]) for i in parsed.issues
            if i.code == "no_kickoff_time" and i.original])
    # Team news (D-029): information only, never a model input. A bad player list must
    # not stop the fixture sync, so it is stored separately and its failure only logged.
    try:
        players = fpl.parse_availability(boot_resp.json(), teams)
        with conn.transaction():
            avail = repo.store_availability(conn, players, sid, registry)
    except Exception as e:   # noqa: BLE001 - logged by type, the sync goes on
        avail = {"error": type(e).__name__}
    check = repo.cross_check_results(conn, comp.code, season, fpl.PROVIDER, "openfootball")
    summary.update({
        "season": season, "snapshot_id": snap, "changes": dict(changes),
        "halftime_restored": restored, "availability": avail, "marked_postponed": postponed,
        "parsed": season_summary(parsed), "cross_check": check,
        "synced_at": datetime.now(UTC).isoformat(),
    })
    log(f"{season}: {len(parsed.matches)} fixtures from FPL ({dict(changes)}), "
        f"{len(parsed.issues) + len(extra)} data-quality issues")
    for i in parsed.issues:
        if i.code == "results_missing":
            log(f"waiting for FPL to finalise: {i.detail}")
    if "error" in avail:
        log(f"team news not stored: {avail['error']}")
    else:
        log(f"team news: {avail['players']} players, {avail['changed']} changed")
    if postponed:
        log(f"marked {postponed} fixtures postponed (no kickoff time in FPL)")
    if restored:
        log(f"restored {restored} half-time scores from earlier observations")
    log(f"cross-check FPL vs OpenFootball: {check['compared']} results compared, "
        f"{check['agree']} agree, {len(check['disagree'])} disagree")
    for d in check["disagree"]:
        log(f"  DISAGREE {d}")
    return summary
