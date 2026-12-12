"""Database writes for the data foundation. All writes are idempotent."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import psycopg
from psycopg.types.json import Jsonb

from soren.config import Competition
from soren.http import RequestRecord, Response
from soren.identity import TeamRegistry
from soren.records import DataQualityIssue, FixtureStatus, IssueAction, MatchRecord

KEPT_HEADERS = ("etag", "last-modified", "date", "x-ratelimit-requests-remaining",
                "x-ratelimit-requests-limit")


def sync_reference(conn: psycopg.Connection, comp: Competition, registry: TeamRegistry) -> None:
    conn.execute(
        """insert into soren.competitions (code, name, country, kind, timezone, enabled)
           values (%s, %s, %s, %s, %s, %s)
           on conflict (code) do update set name = excluded.name, country = excluded.country,
             timezone = excluded.timezone, enabled = excluded.enabled""",
        (comp.code, comp.name, comp.country, comp.kind, comp.timezone, comp.enabled),
    )
    for provider, value in comp.providers.items():
        _mapping(conn, provider, "competition", None, str(value), comp.code)
    for team in registry.teams.values():
        conn.execute(
            "insert into soren.teams (id, name) values (%s, %s) "
            "on conflict (id) do update set name = excluded.name",
            (team.id, team.name),
        )
        for provider, values in team.providers.items():
            for v in values:
                _mapping(conn, provider, "team", comp.code, v, team.id)


def _mapping(conn, provider, entity_type, competition, value, canonical_id) -> None:
    row = conn.execute(
        """insert into soren.provider_mappings
             (provider, entity_type, competition_code, provider_value, canonical_id)
           values (%s, %s, %s, %s, %s)
           on conflict (provider, entity_type, competition_code, provider_value) do nothing
           returning id""",
        (provider, entity_type, competition, value, canonical_id),
    ).fetchone()
    if row is None:
        existing = conn.execute(
            """select canonical_id from soren.provider_mappings
               where provider=%s and entity_type=%s and competition_code is not distinct from %s
                 and provider_value=%s""",
            (provider, entity_type, competition, value),
        ).fetchone()
        if existing["canonical_id"] != canonical_id:
            raise ValueError(
                f"{provider} {entity_type} {value!r} is already mapped to "
                f"{existing['canonical_id']!r}; refusing to remap to {canonical_id!r}"
            )


def season_id(conn: psycopg.Connection, competition: str, label: str) -> int:
    row = conn.execute(
        """insert into soren.seasons (competition_code, label) values (%s, %s)
           on conflict (competition_code, label) do update set label = excluded.label
           returning id""",
        (competition, label),
    ).fetchone()
    return row["id"]


def store_snapshot(conn: psycopg.Connection, provider: str, resource: str, resp: Response,
                   payload, source_updated_at: datetime | None = None) -> int:
    headers = {k: v for k, v in ((k.lower(), v) for k, v in resp.headers.items())
               if k in KEPT_HEADERS}
    row = conn.execute(
        """insert into soren.source_snapshots
             (provider, resource, url, http_status, content_sha256, byte_size, payload,
              response_headers, source_updated_at, first_retrieved_at, last_retrieved_at)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           on conflict (provider, resource, content_sha256) do update set
             last_retrieved_at = greatest(soren.source_snapshots.last_retrieved_at,
                                          excluded.last_retrieved_at),
             retrieval_count = soren.source_snapshots.retrieval_count + 1
           returning id""",
        (provider, resource, resp.url, resp.status, resp.sha256, len(resp.body), Jsonb(payload),
         Jsonb(headers), source_updated_at, resp.retrieved_at, resp.retrieved_at),
    ).fetchone()
    return row["id"]


def upsert_fixture(conn: psycopg.Connection, rec: MatchRecord, season: int,
                   snapshot_id: int) -> tuple[int, str, list[DataQualityIssue]]:
    """Insert or update a fixture from a provider record.

    Returns (fixture_id, change, issues) where change is one of
    'inserted' | 'updated' | 'unchanged' | 'kept_existing_result'.
    A finished result is never downgraded to an unscored status by a later snapshot.
    """
    issues: list[DataQualityIssue] = []
    existing = conn.execute(
        """select id, status, kickoff_utc, kickoff_date, round, home_goals, away_goals,
                  home_goals_ht, away_goals_ht
           from soren.fixtures
           where competition_code=%s and season_id=%s and home_team_id=%s and away_team_id=%s
           for update""",
        (rec.competition, season, rec.home_team_id, rec.away_team_id),
    ).fetchone()
    new = {
        "status": rec.status.value, "kickoff_utc": rec.kickoff_utc,
        "kickoff_date": rec.kickoff_date, "round": rec.round,
        "home_goals": rec.home_goals, "away_goals": rec.away_goals,
        "home_goals_ht": rec.home_goals_ht, "away_goals_ht": rec.away_goals_ht,
    }
    if existing is None:
        fid = conn.execute(
            """insert into soren.fixtures
                 (competition_code, season_id, home_team_id, away_team_id, round, kickoff_date,
                  kickoff_utc, status, home_goals, away_goals, home_goals_ht, away_goals_ht,
                  result_snapshot_id)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
            (rec.competition, season, rec.home_team_id, rec.away_team_id, rec.round,
             rec.kickoff_date, rec.kickoff_utc, rec.status.value, rec.home_goals, rec.away_goals,
             rec.home_goals_ht, rec.away_goals_ht,
             snapshot_id if rec.status is FixtureStatus.FINISHED else None),
        ).fetchone()["id"]
        change = "inserted"
    else:
        fid = existing["id"]
        old = {k: existing[k] for k in new}
        change = "unchanged"
        if old["status"] == "finished" and rec.status is not FixtureStatus.FINISHED:
            issues.append(_issue(rec, "result_regressed", IssueAction.FLAGGED,
                                 f"stored result {old['home_goals']}-{old['away_goals']} kept; "
                                 f"new snapshot reports status {rec.status.value} without score",
                                 original=_score(old), corrected={"status": rec.status.value}))
            change = "kept_existing_result"
        elif old != new:
            if (old["status"] == "finished" and rec.status is FixtureStatus.FINISHED
                    and (old["home_goals"], old["away_goals"]) != (rec.home_goals, rec.away_goals)):
                issues.append(_issue(rec, "score_changed", IssueAction.FLAGGED,
                                     "provider changed a recorded full-time score",
                                     original=_score(old), corrected=_score(new)))
            conn.execute(
                """update soren.fixtures set round=%s, kickoff_date=%s, kickoff_utc=%s, status=%s,
                     home_goals=%s, away_goals=%s, home_goals_ht=%s, away_goals_ht=%s,
                     result_snapshot_id = case when %s = 'finished' then %s
                                               else result_snapshot_id end,
                     updated_at=now()
                   where id=%s""",
                (rec.round, rec.kickoff_date, rec.kickoff_utc, rec.status.value, rec.home_goals,
                 rec.away_goals, rec.home_goals_ht, rec.away_goals_ht, rec.status.value,
                 snapshot_id, fid),
            )
            change = "updated"
    conn.execute(
        """insert into soren.fixture_observations
             (fixture_id, provider, provider_key, snapshot_id, status, kickoff_utc, kickoff_date,
              home_goals, away_goals, home_goals_ht, away_goals_ht)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           on conflict (fixture_id, provider, snapshot_id) do nothing""",
        (fid, rec.provider, rec.provider_key, snapshot_id, rec.status.value, rec.kickoff_utc,
         rec.kickoff_date, rec.home_goals, rec.away_goals, rec.home_goals_ht, rec.away_goals_ht),
    )
    return fid, change, issues


def _score(d: dict) -> dict:
    return {"status": d["status"], "ft": [d["home_goals"], d["away_goals"]],
            "ht": [d["home_goals_ht"], d["away_goals_ht"]]}


def _issue(rec: MatchRecord, code, action, detail, original=None, corrected=None):
    return DataQualityIssue(provider=rec.provider, competition=rec.competition, season=rec.season,
                            provider_key=rec.provider_key, code=code, action=action,
                            detail=detail, original=original, corrected=corrected)


def record_issues(conn: psycopg.Connection, issues: list[DataQualityIssue],
                  snapshot_id: int | None) -> None:
    for i in issues:
        conn.execute(
            """insert into soren.data_quality_issues
                 (snapshot_id, provider, competition, season, provider_key, code, action, detail,
                  original, corrected)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (snapshot_id, code, provider_key) do update
                 set last_seen_at = now(), detail = excluded.detail""",
            (snapshot_id, i.provider, i.competition, i.season, i.provider_key, i.code,
             i.action.value, i.detail, _j(i.original), _j(i.corrected)),
        )


def _j(v):
    return Jsonb(json.loads(json.dumps(v, default=str))) if v is not None else None


def record_request(conn: psycopg.Connection, run_id: int | None, r: RequestRecord) -> None:
    conn.execute(
        """insert into soren.api_requests
             (run_id, provider, method, url, status, duration_ms, attempt, from_cache,
              error_kind, requested_at)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (run_id, r.provider, r.method, r.url, r.status, r.duration_ms, r.attempt, r.from_cache,
         r.error_kind, r.requested_at),
    )


def requests_today(conn: psycopg.Connection, provider: str, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    row = conn.execute(
        """select count(*) as n from soren.api_requests
           where provider=%s and not from_cache
             and requested_at >= date_trunc('day', %s::timestamptz at time zone 'UTC')
                                 at time zone 'UTC'""",
        (provider, now),
    ).fetchone()
    return int(row["n"])
