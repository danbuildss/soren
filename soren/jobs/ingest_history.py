"""Historical ingestion: OpenFootball season files -> validated fixtures in Postgres."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime

import psycopg

from soren.config import Competition
from soren.db import repository as repo
from soren.errors import ProviderError
from soren.http import ProviderClient
from soren.identity import TeamRegistry
from soren.providers import openfootball as of
from soren.records import ParsedSeason


def fetch_and_parse(client: ProviderClient, comp: Competition, registry: TeamRegistry,
                    season: str, as_of: datetime | None = None):
    file_code = str(comp.providers["openfootball"])
    resp = of.fetch_season(client, season, file_code)
    payload = resp.json()
    parsed = of.parse_season(payload, competition=comp.code, season=season, registry=registry,
                             timezone=comp.timezone, as_of=as_of or resp.retrieved_at)
    return resp, payload, parsed


def ingest_history(conn: psycopg.Connection, client: ProviderClient, comp: Competition,
                   registry: TeamRegistry, seasons: list[str], *,
                   as_of: datetime | None = None,
                   summary: dict | None = None,
                   log: Callable[[str], None] = print) -> dict:
    """Ingest each season in its own transaction. Re-running is safe (idempotent).

    A season that does not exist at the source (HTTP 404) is reported as unavailable.
    Any other provider failure is recorded under summary['failed'] and the remaining
    seasons still run; the job is then marked failed by job_run.
    """
    summary = summary if summary is not None else {}
    summary.setdefault("seasons", {})
    with conn.transaction():
        repo.sync_reference(conn, comp, registry)
    for season in seasons:
        try:
            resp, payload, parsed = fetch_and_parse(client, comp, registry, season, as_of)
        except ProviderError as e:
            if e.status == 404:
                summary["seasons"][season] = {"available": False}
                log(f"{season}: not available at source (404)")
                continue
            summary.setdefault("failed", []).append(season)
            summary["seasons"][season] = {"error": str(e)}
            log(f"{season}: FAILED {e}")
            continue
        with conn.transaction():
            snap = repo.store_snapshot(conn, of.PROVIDER, f"season:{comp.code}:{season}", resp,
                                       payload)
            sid = repo.season_id(conn, comp.code, season)
            changes: Counter[str] = Counter()
            extra = []
            for rec in parsed.matches:
                _, change, issues = repo.upsert_fixture(conn, rec, sid, snap)
                changes[change] += 1
                extra.extend(issues)
            repo.record_issues(conn, parsed.issues + extra, snap)
        summary["seasons"][season] = season_summary(parsed) | {
            "snapshot_id": snap, "changes": dict(changes),
        }
        log(f"{season}: {len(parsed.matches)} fixtures ({dict(changes)}), "
            f"{len(parsed.issues) + len(extra)} data-quality issues")
    summary["ingested_at"] = datetime.now(UTC).isoformat()
    return summary


def season_summary(p: ParsedSeason) -> dict:
    status = Counter(m.status.value for m in p.matches)
    return {
        "available": True,
        "fixtures": len(p.matches),
        "teams": len({m.home_team_id for m in p.matches} | {m.away_team_id for m in p.matches}),
        "status": dict(status),
        "with_ht": sum(m.home_goals_ht is not None for m in p.matches),
        "with_time": sum(m.kickoff_utc is not None for m in p.matches),
        "first_date": _iso(min((m.kickoff_date for m in p.matches), default=None)),
        "last_date": _iso(max((m.kickoff_date for m in p.matches), default=None)),
        "issues": dict(Counter(f"{i.code}:{i.action.value}" for i in p.issues)),
    }


def _iso(d):
    return d.isoformat() if d else None
