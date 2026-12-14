"""football-data.co.uk season CSVs — Soren's second results source (D-009, chosen by Dan).

Free, no key, one CSV per league season, e.g.
  https://www.football-data.co.uk/mmz4281/2627/E0.csv   (E0 = Premier League)
Long used in academic football-forecasting work. The CSV lists played matches only and
is updated roughly weekly. Columns used: Date (dd/mm/yyyy), Time (UK), HomeTeam,
AwayTeam, FTHG, FTAG, HTHG, HTAG.

Role 1: CONFIRM results. Its rows become fixture observations only; it never changes a
fixture's status, kickoff or score (FPL remains the source for those, D-011).
Role 2 (D-016): bookmaker odds as an evaluation yardstick, see `ODDS_SOURCES`. Odds are
never a model input. Which columns a file has differs by season, so each source is used
only where its three columns are all present and valid.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from soren.errors import ProviderError, UnknownTeamError
from soren.http import Budget, ProviderClient
from soren.identity import TeamRegistry
from soren.records import (
    DataQualityIssue,
    FixtureStatus,
    IssueAction,
    MatchRecord,
    ParsedSeason,
)

PROVIDER = "football_data_uk"
BASE_URL = "https://www.football-data.co.uk"
REQUIRED = ("Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG")
KEPT = ("Div", "Date", "Time", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "HTHG", "HTAG", "FTR")


# source -> (timing, columns home/draw/away, fallback columns). "pre" prices are collected
# by football-data.co.uk before the round (Friday afternoon for weekend matches); "closing"
# prices are the last ones before kickoff.
ODDS_SOURCES: dict[str, tuple[str, tuple[str, str, str], tuple[str, str, str] | None]] = {
    "pinnacle_closing": ("closing", ("PSCH", "PSCD", "PSCA"), None),
    "average_closing": ("closing", ("AvgCH", "AvgCD", "AvgCA"), None),
    "pinnacle_pre": ("pre", ("PSH", "PSD", "PSA"), None),
    "average_pre": ("pre", ("AvgH", "AvgD", "AvgA"), ("BbAvH", "BbAvD", "BbAvA")),
}


def _price(value: str | None) -> float | None:
    try:
        v = float((value or "").strip())
    except ValueError:
        return None
    return v if 1.0 < v < 1000 else None


def row_odds(row: dict) -> dict[str, tuple[str, tuple[float, float, float]]]:
    """{source: (timing, (home, draw, away) decimal odds)} for every complete source."""
    out = {}
    for source, (timing, cols, fallback) in ODDS_SOURCES.items():
        for c in (cols, fallback):
            if c is None:
                continue
            prices = tuple(_price(row.get(k)) for k in c)
            if all(p is not None for p in prices):
                out[source] = (timing, prices)
                break
    return out


def odds_columns(rows: list[dict]) -> list[str]:
    """Every odds column used by ODDS_SOURCES that this file has (for the snapshot)."""
    if not rows:
        return []
    wanted = [k for _, cols, fb in ODDS_SOURCES.values() for c in (cols, fb) if c for k in c]
    return [k for k in wanted if k in rows[0]]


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


def decode(body: bytes) -> str:
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("latin-1")


def _date(value: str) -> date:
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(value.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unparseable date {value!r}")


def _goals(value: str | None) -> int | None:
    value = (value or "").strip()
    return int(value) if value.isdigit() else None


def kept_rows(rows: list[dict]) -> list[dict]:
    """The only columns Soren stores (no odds)."""
    return [{k: r.get(k) for k in KEPT if k in r} for r in rows]


def parse_season(rows: list[dict], *, competition: str, season: str, registry: TeamRegistry,
                 timezone: str) -> ParsedSeason:
    """Validate CSV rows into finished MatchRecords. Pure: no I/O. Unknown team names stop
    the import (never guessed); a row without a usable score is flagged and skipped."""
    tz = ZoneInfo(timezone)
    records: list[MatchRecord] = []
    issues: list[DataQualityIssue] = []
    seen: set[tuple[str, str]] = set()
    for r in rows:
        home = registry.resolve(PROVIDER, r["HomeTeam"].strip())
        away = registry.resolve(PROVIDER, r["AwayTeam"].strip())
        key = f"{season}:{home}:{away}"
        hg, ag = _goals(r.get("FTHG")), _goals(r.get("FTAG"))
        hh, ha = _goals(r.get("HTHG")), _goals(r.get("HTAG"))
        try:
            day = _date(r["Date"])
        except ValueError as e:
            issues.append(DataQualityIssue(provider=PROVIDER, competition=competition,
                                           season=season, provider_key=key,
                                           code="invalid_date", action=IssueAction.REJECTED,
                                           detail=str(e)))
            continue
        if hg is None or ag is None:
            issues.append(DataQualityIssue(provider=PROVIDER, competition=competition,
                                           season=season, provider_key=key,
                                           code="no_score", action=IssueAction.FLAGGED,
                                           detail="row without a full-time score; skipped"))
            continue
        if (home, away) in seen:
            raise ProviderError(PROVIDER, "parse", f"duplicate row {home} v {away}")
        seen.add((home, away))
        local_t = None
        kickoff = None
        if (r.get("Time") or "").strip():
            try:
                local_t = time.fromisoformat(r["Time"].strip())
                kickoff = datetime.combine(day, local_t, tz).astimezone(UTC)
            except ValueError:
                local_t = None
        if hh is not None and ha is not None and (hh > hg or ha > ag):
            issues.append(DataQualityIssue(provider=PROVIDER, competition=competition,
                                           season=season, provider_key=key,
                                           code="halftime_exceeds_fulltime",
                                           action=IssueAction.DROPPED_FIELD,
                                           detail="half-time score dropped"))
            hh = ha = None
        if (hh is None) != (ha is None):
            hh = ha = None
        records.append(MatchRecord(
            competition=competition, season=season, provider=PROVIDER, provider_key=key,
            home_team_id=home, away_team_id=away, kickoff_date=day,
            kickoff_local_time=local_t, kickoff_utc=kickoff, status=FixtureStatus.FINISHED,
            home_goals=hg, away_goals=ag, home_goals_ht=hh, away_goals_ht=ha))
    return ParsedSeason(competition=competition, season=season, provider=PROVIDER,
                        source_name="football-data.co.uk", matches=records, issues=issues)


# Odds loading (D-016) counts against its own daily budget, so a big odds load cannot use
# up the requests the results check (D-009) needs: run 49175909548 was refused that way.
ODDS_PROVIDER = "football_data_uk_odds"


def make_client(budget: Budget, *, provider: str = PROVIDER, **kw) -> ProviderClient:
    return ProviderClient(provider, budget, base_url=BASE_URL, **kw)


def check(season: str, registry: TeamRegistry, budget: Budget | None = None,
          client: ProviderClient | None = None) -> dict:
    client = client or ProviderClient(PROVIDER, budget or Budget(PROVIDER, 2),
                                      base_url=BASE_URL, max_attempts=1)
    resp = client.get(season_path(season))
    rows = parse_rows(decode(resp.body))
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
            dates.append(_date(r["Date"]))
        except ValueError:
            pass
    scored = [r for r in rows if r["FTHG"].strip().isdigit() and r["FTAG"].strip().isdigit()]
    return {"url": resp.url, "bytes": len(resp.body), "results": len(scored),
            "teams": len(names), "unmapped_team_names": unmapped,
            "latest_result_date": max(dates).isoformat() if dates else None}
