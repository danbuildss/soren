"""OpenFootball (football.json) adapter — public-domain (CC0) historical fixtures/results.

Source: https://github.com/openfootball/football.json  (raw files, no API key).

Known format variations handled here (observed 2010-11..2026-27, see docs/data-audit.md):
  * ``score: {"ft": [h, a], "ht": [h, a]}``  — normal
  * ``score: {"ft": [0, 0]}``                — 0-0 without half-time (older seasons)
  * ``score: [h, a]``                        — bare full-time list (0-0s in 2025-26+)
  * no ``score`` key                         — not played / not yet reported
  * 2019-20 Matchdays 32-38 are dated a year early (2019-07 instead of 2020-07);
    repaired by a documented rule and logged as a data-quality issue.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from soren.errors import DataValidationError, UnknownTeamError
from soren.http import ProviderClient, Response
from soren.identity import TeamRegistry
from soren.records import (
    DataQualityIssue,
    FixtureStatus,
    IssueAction,
    MatchRecord,
    ParsedSeason,
)

PROVIDER = "openfootball"
BASE_URL = "https://raw.githubusercontent.com/openfootball/football.json/master"
SEASON_RE = re.compile(r"^(\d{4})-(\d{2})$")


def season_url(season: str, file_code: str) -> str:
    return f"{BASE_URL}/{season}/{file_code}.json"


def seasons_between(first: str, last: str) -> list[str]:
    a, b = int(first[:4]), int(last[:4])
    return [f"{y}-{(y + 1) % 100:02d}" for y in range(a, b + 1)]


def fetch_season(client: ProviderClient, season: str, file_code: str) -> Response:
    return client.get(season_url(season, file_code))


def _parse_score(raw) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    """Return (ft, ht). Raises ValueError on malformed shapes."""
    if raw is None:
        return None, None
    if isinstance(raw, list):
        return _pair(raw), None
    if isinstance(raw, dict):
        unknown = set(raw) - {"ft", "ht", "et", "p"}
        if unknown:
            raise ValueError(f"unknown score keys {sorted(unknown)}")
        if "et" in raw or "p" in raw:
            raise ValueError("extra-time/penalty scores are not expected in a league")
        ft = _pair(raw["ft"]) if "ft" in raw else None
        ht = _pair(raw["ht"]) if "ht" in raw else None
        if ft is None and ht is not None:
            raise ValueError("half-time score without full-time score")
        return ft, ht
    raise ValueError(f"unexpected score type {type(raw).__name__}")


def _pair(v) -> tuple[int, int]:
    if (
        not isinstance(v, list)
        or len(v) != 2
        or not all(isinstance(x, int) and not isinstance(x, bool) for x in v)
    ):
        raise ValueError(f"score must be a pair of integers, got {v!r}")
    return v[0], v[1]


def _round_number(r: str | None) -> int | None:
    m = re.search(r"(\d+)$", r or "")
    return int(m.group(1)) if m else None


def parse_season(
    payload: dict,
    *,
    competition: str,
    season: str,
    registry: TeamRegistry,
    timezone: str,
    as_of: datetime,
) -> ParsedSeason:
    """Validate and normalise one season file. Pure: no I/O.

    ``as_of`` is the retrieval time; it decides whether an unscored match is
    ``scheduled`` (kickoff in the future) or ``result_unavailable`` (kickoff passed).
    """
    if not SEASON_RE.match(season):
        raise DataValidationError(f"bad season {season!r}")
    if as_of.tzinfo is None:
        raise ValueError("as_of must be timezone-aware")
    if not isinstance(payload, dict) or not isinstance(payload.get("matches"), list):
        raise DataValidationError(f"{season}: payload has no 'matches' list")

    tz = ZoneInfo(timezone)
    issues: list[DataQualityIssue] = []

    def issue(key, code, action, detail, original=None, corrected=None):
        issues.append(DataQualityIssue(
            provider=PROVIDER, competition=competition, season=season, provider_key=key,
            code=code, action=action, detail=detail, original=original, corrected=corrected,
        ))

    raw_matches = payload["matches"]
    # Season start = earliest Matchday-1 date. Used to detect year-shifted dates.
    md1_dates = []
    for m in raw_matches:
        if isinstance(m, dict) and _round_number(m.get("round")) == 1:
            try:
                md1_dates.append(date.fromisoformat(m["date"]))
            except (KeyError, TypeError, ValueError):
                pass
    season_start = min(md1_dates) if md1_dates else None

    records: list[MatchRecord] = []
    seen: dict[tuple[str, str], str] = {}
    for idx, m in enumerate(raw_matches):
        if not isinstance(m, dict):
            issue(None, "malformed_match", IssueAction.REJECTED, f"match #{idx} is not an object")
            continue
        t1, t2 = m.get("team1"), m.get("team2")
        key = f"{season}:{t1}:{t2}"
        try:
            home = registry.resolve(PROVIDER, t1)
            away = registry.resolve(PROVIDER, t2)
        except UnknownTeamError:
            raise  # identity problems stop the ingest; they must be fixed by a human

        try:
            d = date.fromisoformat(m["date"])
        except (KeyError, TypeError, ValueError):
            issue(key, "invalid_date", IssueAction.REJECTED, f"unparseable date {m.get('date')!r}")
            continue

        rnd = m.get("round")
        rnum = _round_number(rnd)
        if season_start and d < season_start and (rnum or 0) > 1:
            try:
                shifted = d.replace(year=d.year + 1)
            except ValueError:  # 29 Feb
                shifted = None
            if shifted and season_start <= shifted <= season_start + timedelta(days=400):
                issue(key, "date_year_shift", IssueAction.REPAIRED,
                      f"{rnd} dated {d} precedes season start {season_start}; "
                      f"shifted +1 year to {shifted}",
                      original={"date": d.isoformat()}, corrected={"date": shifted.isoformat()})
                d = shifted
            else:
                issue(key, "date_before_season", IssueAction.REJECTED,
                      f"{rnd} dated {d} precedes season start {season_start}")
                continue

        local_time = None
        if m.get("time"):
            try:
                local_time = time.fromisoformat(m["time"])
            except ValueError:
                issue(key, "invalid_time", IssueAction.DROPPED_FIELD,
                      f"unparseable time {m['time']!r}; kickoff time unknown")
        kickoff_utc = (
            datetime.combine(d, local_time, tzinfo=tz).astimezone(UTC) if local_time else None
        )

        try:
            ft, ht = _parse_score(m.get("score"))
        except ValueError as e:
            issue(key, "invalid_score", IssueAction.REJECTED, str(e),
                  original={"score": m.get("score")})
            continue
        if ft and ht and (ht[0] > ft[0] or ht[1] > ft[1]):
            issue(key, "ht_exceeds_ft", IssueAction.DROPPED_FIELD,
                  f"half-time {ht} exceeds full-time {ft}; half-time discarded",
                  original={"ht": list(ht), "ft": list(ft)})
            ht = None

        if ft:
            status = FixtureStatus.FINISHED
        else:
            # Without a time, treat the whole local day as the kickoff window.
            reference = kickoff_utc or datetime.combine(
                d + timedelta(days=1), time(0), tzinfo=tz
            ).astimezone(UTC)
            status = (
                FixtureStatus.SCHEDULED if reference > as_of else FixtureStatus.RESULT_UNAVAILABLE
            )

        pair = (home, away)
        if pair in seen:
            raise DataValidationError(
                f"{season}: duplicate fixture {home} v {away} ({seen[pair]} and {key}); "
                "a league season holds each home/away pairing once"
            )
        seen[pair] = key

        records.append(MatchRecord(
            competition=competition, season=season, provider=PROVIDER, provider_key=key,
            home_team_id=home, away_team_id=away, round=rnd, kickoff_date=d,
            kickoff_local_time=local_time, kickoff_utc=kickoff_utc, status=status,
            home_goals=ft[0] if ft else None, away_goals=ft[1] if ft else None,
            home_goals_ht=ht[0] if ht else None, away_goals_ht=ht[1] if ht else None,
        ))

    teams = {r.home_team_id for r in records} | {r.away_team_id for r in records}
    expected = len(teams) * (len(teams) - 1)
    if records and len(records) != expected:
        issue(None, "incomplete_season", IssueAction.FLAGGED,
              f"{len(records)} fixtures for {len(teams)} teams; a full double round-robin "
              f"has {expected}")
    unavailable = sum(r.status is FixtureStatus.RESULT_UNAVAILABLE for r in records)
    if unavailable:
        issue(None, "results_missing", IssueAction.FLAGGED,
              f"{unavailable} fixtures have passed kickoff (as of {as_of.isoformat()}) "
              "but the source has no result; they are not used as results")

    return ParsedSeason(
        competition=competition, season=season, provider=PROVIDER,
        source_name=payload.get("name"), matches=records, issues=issues,
    )
