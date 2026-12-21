"""Database writes for the data foundation. All writes are idempotent."""

from __future__ import annotations

import json
from collections import Counter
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


FIELDS = ("status", "kickoff_utc", "kickoff_date", "round", "home_goals", "away_goals",
          "home_goals_ht", "away_goals_ht")


def _values(rec: MatchRecord) -> dict:
    return {
        "status": rec.status.value, "kickoff_utc": rec.kickoff_utc,
        "kickoff_date": rec.kickoff_date, "round": rec.round,
        "home_goals": rec.home_goals, "away_goals": rec.away_goals,
        "home_goals_ht": rec.home_goals_ht, "away_goals_ht": rec.away_goals_ht,
    }


def upsert_fixtures(conn: psycopg.Connection, records: list[MatchRecord], season: int,
                    snapshot_id: int) -> tuple[Counter, list[DataQualityIssue]]:
    """Insert or update one season's fixtures from a provider snapshot, in batches.

    Per record the change is one of 'inserted' | 'updated' | 'unchanged' |
    'kept_existing_result'. A finished result is never downgraded to an unscored status
    by a later snapshot. Uses a handful of round trips per season regardless of size
    (the database may be far away).
    """
    changes: Counter = Counter()
    issues: list[DataQualityIssue] = []
    if not records:
        return changes, issues
    competition = records[0].competition
    existing = {
        (r["home_team_id"], r["away_team_id"]): r
        for r in conn.execute(
            f"""select id, home_team_id, away_team_id, {", ".join(FIELDS)}
                from soren.fixtures where competition_code=%s and season_id=%s for update""",
            (competition, season),
        ).fetchall()
    }
    inserts, updates = [], []
    for rec in records:
        new = _values(rec)
        old_row = existing.get((rec.home_team_id, rec.away_team_id))
        if (old_row is not None and rec.home_goals_ht is None
                and old_row["home_goals_ht"] is not None
                and (old_row["home_goals"], old_row["away_goals"])
                == (rec.home_goals, rec.away_goals)):
            # This provider does not publish half-time scores; keep the one we have.
            rec = rec.model_copy(update={"home_goals_ht": old_row["home_goals_ht"],
                                         "away_goals_ht": old_row["away_goals_ht"]})
            new = _values(rec)
        if old_row is None:
            inserts.append(rec)
            changes["inserted"] += 1
            continue
        old = {k: old_row[k] for k in FIELDS}
        if old["status"] == "finished" and rec.status is not FixtureStatus.FINISHED:
            issues.append(_issue(rec, "result_regressed", IssueAction.FLAGGED,
                                 f"stored result {old['home_goals']}-{old['away_goals']} kept; "
                                 f"new snapshot reports status {rec.status.value} without score",
                                 original=_score(old), corrected={"status": rec.status.value}))
            changes["kept_existing_result"] += 1
        elif old != new:
            if (old["status"] == "finished" and rec.status is FixtureStatus.FINISHED
                    and (old["home_goals"], old["away_goals"]) != (rec.home_goals, rec.away_goals)):
                issues.append(_issue(rec, "score_changed", IssueAction.FLAGGED,
                                     "provider changed a recorded full-time score",
                                     original=_score(old), corrected=_score(new)))
            updates.append((rec, old_row["id"]))
            changes["updated"] += 1
        else:
            changes["unchanged"] += 1

    with conn.cursor() as cur:
        if inserts:
            cur.executemany(
                """insert into soren.fixtures
                     (competition_code, season_id, home_team_id, away_team_id, round,
                      kickoff_date, kickoff_utc, status, home_goals, away_goals, home_goals_ht,
                      away_goals_ht, result_snapshot_id)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                [(r.competition, season, r.home_team_id, r.away_team_id, r.round,
                  r.kickoff_date, r.kickoff_utc, r.status.value, r.home_goals, r.away_goals,
                  r.home_goals_ht, r.away_goals_ht,
                  snapshot_id if r.status is FixtureStatus.FINISHED else None) for r in inserts],
            )
        if updates:
            cur.executemany(
                """update soren.fixtures set round=%s, kickoff_date=%s, kickoff_utc=%s,
                     status=%s, home_goals=%s, away_goals=%s, home_goals_ht=%s,
                     away_goals_ht=%s,
                     result_snapshot_id = case when %s = 'finished' then %s
                                               else result_snapshot_id end,
                     updated_at=now()
                   where id=%s""",
                [(r.round, r.kickoff_date, r.kickoff_utc, r.status.value, r.home_goals,
                  r.away_goals, r.home_goals_ht, r.away_goals_ht, r.status.value, snapshot_id,
                  fid) for r, fid in updates],
            )
    ids = {
        (r["home_team_id"], r["away_team_id"]): r["id"]
        for r in conn.execute(
            "select id, home_team_id, away_team_id from soren.fixtures "
            "where competition_code=%s and season_id=%s", (competition, season)).fetchall()
    }
    with conn.cursor() as cur:
        cur.executemany(
            """insert into soren.fixture_observations
                 (fixture_id, provider, provider_key, snapshot_id, status, kickoff_utc,
                  kickoff_date, home_goals, away_goals, home_goals_ht, away_goals_ht)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (fixture_id, provider, snapshot_id) do nothing""",
            [(ids[(r.home_team_id, r.away_team_id)], r.provider, r.provider_key, snapshot_id,
              r.status.value, r.kickoff_utc, r.kickoff_date, r.home_goals, r.away_goals,
              r.home_goals_ht, r.away_goals_ht) for r in records],
        )
    return changes, issues


def _score(d: dict) -> dict:
    return {"status": d["status"], "ft": [d["home_goals"], d["away_goals"]],
            "ht": [d["home_goals_ht"], d["away_goals_ht"]]}


def _issue(rec: MatchRecord, code, action, detail, original=None, corrected=None):
    return DataQualityIssue(provider=rec.provider, competition=rec.competition, season=rec.season,
                            provider_key=rec.provider_key, code=code, action=action,
                            detail=detail, original=original, corrected=corrected)


def record_issues(conn: psycopg.Connection, issues: list[DataQualityIssue],
                  snapshot_id: int | None) -> None:
    if not issues:
        return
    with conn.cursor() as cur:
        cur.executemany(
            """insert into soren.data_quality_issues
                 (snapshot_id, provider, competition, season, provider_key, code, action, detail,
                  original, corrected)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (snapshot_id, code, provider_key) do update
                 set last_seen_at = now(), detail = excluded.detail""",
            [(snapshot_id, i.provider, i.competition, i.season, i.provider_key, i.code,
              i.action.value, i.detail, _j(i.original), _j(i.corrected)) for i in issues],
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


def cross_check_results(conn: psycopg.Connection, competition: str, season: str,
                        provider_a: str, provider_b: str) -> dict:
    """Compare the latest finished score each provider reported for the same fixtures."""
    rows = conn.execute(
        """with latest as (
             select distinct on (o.fixture_id, o.provider)
                    o.fixture_id, o.provider, o.home_goals, o.away_goals
             from soren.fixture_observations o
             join soren.fixtures f on f.id = o.fixture_id
             join soren.seasons s on s.id = f.season_id
             where f.competition_code = %s and s.label = %s and o.status = 'finished'
               and o.provider in (%s, %s)
             order by o.fixture_id, o.provider, o.observed_at desc, o.id desc)
           select f.home_team_id, f.away_team_id, f.kickoff_date,
                  a.home_goals ah, a.away_goals aa, b.home_goals bh, b.away_goals ba
           from latest a join latest b on a.fixture_id = b.fixture_id
           join soren.fixtures f on f.id = a.fixture_id
           where a.provider = %s and b.provider = %s
           order by f.kickoff_date""",
        (competition, season, provider_a, provider_b, provider_a, provider_b),
    ).fetchall()
    disagree = [
        {"fixture": f"{r['home_team_id']} v {r['away_team_id']}",
         "date": r["kickoff_date"].isoformat(),
         provider_a: f"{r['ah']}-{r['aa']}", provider_b: f"{r['bh']}-{r['ba']}"}
        for r in rows if (r["ah"], r["aa"]) != (r["bh"], r["ba"])
    ]
    return {"providers": [provider_a, provider_b], "compared": len(rows),
            "agree": len(rows) - len(disagree), "disagree": disagree}


def restore_halftime(conn: psycopg.Connection, competition: str, season: str) -> int:
    """Re-fill half-time scores erased by a provider that does not publish them, from the
    latest observation that had one with the same full-time score. Idempotent."""
    cur = conn.execute(
        """with best as (
             select distinct on (o.fixture_id) o.fixture_id, o.home_goals_ht, o.away_goals_ht,
                    o.home_goals, o.away_goals
             from soren.fixture_observations o
             where o.home_goals_ht is not null
             order by o.fixture_id, o.observed_at desc, o.id desc)
           update soren.fixtures f
              set home_goals_ht = b.home_goals_ht, away_goals_ht = b.away_goals_ht,
                  updated_at = now()
           from best b, soren.seasons s
           where b.fixture_id = f.id and s.id = f.season_id
             and f.competition_code = %s and s.label = %s
             and f.status = 'finished' and f.home_goals_ht is null
             and (b.home_goals, b.away_goals) = (f.home_goals, f.away_goals)""",
        (competition, season),
    )
    return cur.rowcount


def confirmed_results(conn: psycopg.Connection, competition: str) -> int:
    """Finished fixtures whose final score at least two providers reported identically."""
    row = conn.execute(
        """with latest as (
             select distinct on (o.fixture_id, o.provider) o.fixture_id, o.provider,
                    o.home_goals, o.away_goals
             from soren.fixture_observations o join soren.fixtures f on f.id = o.fixture_id
             where f.competition_code = %s and o.status = 'finished'
             order by o.fixture_id, o.provider, o.observed_at desc, o.id desc)
           select count(*) as n from (
             select l.fixture_id from latest l join soren.fixtures f on f.id = l.fixture_id
             where (l.home_goals, l.away_goals) = (f.home_goals, f.away_goals)
             group by l.fixture_id having count(distinct l.provider) >= 2) x""",
        (competition,),
    ).fetchone()
    return int(row["n"])


def mark_postponed(conn: psycopg.Connection, competition: str, season: int,
                   pairs: list[tuple[str, str]]) -> int:
    """A provider dropped these fixtures' kickoff times (FPL's sign of a postponement).

    Stored fixtures that have not been played are marked 'postponed' so they are neither
    forecast nor expected to have a result. When the provider gives a new date, the next
    upsert sets them back to 'scheduled'. Finished results are never touched.
    """
    n = 0
    for home, away in pairs:
        n += conn.execute(
            """update soren.fixtures set status='postponed', updated_at=now()
               where competition_code=%s and season_id=%s and home_team_id=%s
                 and away_team_id=%s and status in ('scheduled', 'result_unavailable')""",
            (competition, season, home, away)).rowcount
    return n


def record_observations(conn: psycopg.Connection, records: list[MatchRecord], season: int,
                        snapshot_id: int) -> tuple[int, list[DataQualityIssue]]:
    """Store a confirming provider's results as observations ONLY.

    Fixtures are matched by (season, home, away). The fixture row itself (status,
    kickoff, score) is never changed: that stays with the primary source. A result for a
    fixture Soren does not know is flagged, never created.
    """
    issues: list[DataQualityIssue] = []
    if not records:
        return 0, issues
    ids = {
        (r["home_team_id"], r["away_team_id"]): r["id"]
        for r in conn.execute(
            "select id, home_team_id, away_team_id from soren.fixtures "
            "where competition_code=%s and season_id=%s",
            (records[0].competition, season)).fetchall()
    }
    rows = []
    for r in records:
        fid = ids.get((r.home_team_id, r.away_team_id))
        if fid is None:
            issues.append(_issue(r, "unknown_fixture", IssueAction.FLAGGED,
                                 f"{r.provider} has a result for {r.home_team_id} v "
                                 f"{r.away_team_id}, which is not a known fixture"))
            continue
        rows.append((fid, r.provider, r.provider_key, snapshot_id, r.status.value,
                     r.kickoff_utc, r.kickoff_date, r.home_goals, r.away_goals,
                     r.home_goals_ht, r.away_goals_ht))
    with conn.cursor() as cur:
        cur.executemany(
            """insert into soren.fixture_observations
                 (fixture_id, provider, provider_key, snapshot_id, status, kickoff_utc,
                  kickoff_date, home_goals, away_goals, home_goals_ht, away_goals_ht)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (fixture_id, provider, snapshot_id) do nothing""", rows)
    return len(rows), issues


def source_disagreements(conn: psycopg.Connection, competition: str, season: str) -> list[dict]:
    """Finished fixtures where the latest scores of two providers differ."""
    return conn.execute(
        """with latest as (
             select distinct on (o.fixture_id, o.provider) o.fixture_id, o.provider,
                    o.home_goals, o.away_goals
             from soren.fixture_observations o
             join soren.fixtures f on f.id = o.fixture_id
             join soren.seasons s on s.id = f.season_id
             where f.competition_code=%s and s.label=%s and o.status='finished'
             order by o.fixture_id, o.provider, o.observed_at desc, o.id desc)
           select f.id, f.home_team_id, f.away_team_id, f.kickoff_date,
                  jsonb_object_agg(l.provider, l.home_goals || '-' || l.away_goals) as scores
           from latest l join soren.fixtures f on f.id = l.fixture_id
           group by f.id
           having count(distinct (l.home_goals, l.away_goals)) > 1
           order by f.kickoff_date""", (competition, season)).fetchall()


def store_availability(conn: psycopg.Connection, players: list[dict], season_id: int,
                       registry, provider: str = "fpl") -> dict:
    """Append a row per player whose status, chance, news or minutes changed (D-029).
    ``team_games`` is the team's finished league matches in the season, so 'regular
    starter' can be judged later from the stored row alone."""
    games = {r["team"]: r["n"] for r in conn.execute(
        """select v.t as team, count(*) as n from soren.fixtures f,
                  lateral (values (f.home_team_id), (f.away_team_id)) v(t)
           where f.season_id=%s and f.status='finished' group by v.t""", (season_id,))}
    latest = {r["player_key"]: r for r in conn.execute(
        """select distinct on (player_key) player_key, team_id, status, chance_next, news,
                  minutes
           from soren.player_availability where season_id=%s
           order by player_key, observed_at desc, id desc""", (season_id,))}
    added = skipped = 0
    for p in players:
        try:
            team_id = registry.resolve(provider, p["team"])
        except Exception:
            skipped += 1
            continue
        old = latest.get(p["player_key"])
        if old and (old["team_id"], old["status"], old["chance_next"], old["news"],
                    old["minutes"]) == (team_id, p["status"], p["chance_next"], p["news"],
                                        p["minutes"]):
            continue
        conn.execute(
            """insert into soren.player_availability (season_id, team_id, provider,
                   player_key, player_name, status, chance_next, news, news_added, minutes,
                   team_games)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (season_id, team_id, provider, p["player_key"], p["player_name"], p["status"],
             p["chance_next"], p["news"], p["news_added"], p["minutes"],
             min(games.get(team_id, 0), 60)))
        added += 1
    return {"players": len(players), "changed": added, "skipped": skipped}
