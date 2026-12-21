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

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from soren.errors import DataValidationError, ProviderError
from soren.http import Budget, ProviderClient
from soren.identity import TeamRegistry
from soren.records import (
    DataQualityIssue,
    FixtureStatus,
    IssueAction,
    MatchRecord,
    ParsedSeason,
)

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


# ----------------------------------------------------------------------------- parsing


def teams_subset(boot: dict) -> list[dict]:
    """The only part of /bootstrap-static/ Soren keeps: id and name per team.
    (The full payload is ~1.5 MB of player data that changes constantly.)"""
    if not isinstance(boot, dict) or not isinstance(boot.get("teams"), list):
        raise DataValidationError("fpl /bootstrap-static/: no teams list")
    out = []
    for t in boot["teams"]:
        if not isinstance(t, dict) or not isinstance(t.get("id"), int) or not t.get("name"):
            raise DataValidationError(f"fpl team entry malformed: {t!r}")
        out.append({"id": t["id"], "name": t["name"], "short_name": t.get("short_name")})
    return out


def _utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("kickoff_time has no timezone")
    return dt.astimezone(UTC)

PROVISIONAL_AFTER = timedelta(hours=6)  # D-022


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def parse_fixtures(teams: list[dict], fixtures, *, competition: str, season: str,
                   registry: TeamRegistry, timezone: str, as_of: datetime) -> ParsedSeason:
    """Validate FPL fixtures into MatchRecords. Pure: no I/O.

    ``finished: true`` with integer scores counts as a result. A provisional full-time
    score (``finished_provisional``, 90+ minutes) counts only once kickoff is more than
    6 hours old, and is flagged (D-022). Live scores are ignored. A fixture without a
    kickoff time (FPL's way of showing a postponed, not-yet-rescheduled match) cannot be
    placed on a date and is flagged.
    """
    if as_of.tzinfo is None:
        raise ValueError("as_of must be timezone-aware")
    if not isinstance(fixtures, list):
        raise DataValidationError("fpl /fixtures/: expected a list")
    tz = ZoneInfo(timezone)
    names = {t["id"]: t["name"] for t in teams}
    team_ids = {tid: registry.resolve(PROVIDER, n) for tid, n in names.items()}
    y0 = int(season[:4])
    window = (date(y0, 7, 1), date(y0 + 1, 6, 30))
    issues: list[DataQualityIssue] = []
    records: list[MatchRecord] = []
    seen: dict[tuple[str, str], str] = {}
    pending: dict[str, str] = {}

    def issue(key, code, action, detail, original=None):
        issues.append(DataQualityIssue(provider=PROVIDER, competition=competition, season=season,
                                       provider_key=key, code=code, action=action,
                                       detail=detail, original=original))

    for f in fixtures:
        if not isinstance(f, dict) or not isinstance(f.get("id"), int):
            issue(None, "malformed_fixture", IssueAction.REJECTED, f"fixture entry {f!r:.80}")
            continue
        key = f"{season}:{f['id']}"
        if f.get("team_h") not in team_ids or f.get("team_a") not in team_ids:
            raise DataValidationError(f"fpl fixture {f['id']} references an unknown team id")
        home, away = team_ids[f["team_h"]], team_ids[f["team_a"]]
        if not f.get("kickoff_time"):
            issue(key, "no_kickoff_time", IssueAction.FLAGGED,
                  f"{home} v {away} has no kickoff time (likely postponed); not stored",
                  original={"event": f.get("event"), "home": home, "away": away})
            continue
        try:
            kickoff = _utc(f["kickoff_time"])
        except (TypeError, ValueError):
            issue(key, "invalid_kickoff", IssueAction.REJECTED,
                  f"unparseable kickoff_time {f.get('kickoff_time')!r}")
            continue
        local = kickoff.astimezone(tz)
        if not (window[0] <= local.date() <= window[1]):
            raise DataValidationError(
                f"fpl fixture {f['id']} on {local.date()} is outside season {season}; "
                "the feed may already have rolled over to another season")
        hs, as_ = f.get("team_h_score"), f.get("team_a_score")
        if f.get("finished"):
            if not (_is_int(hs) and _is_int(as_)):
                issue(key, "finished_without_score", IssueAction.FLAGGED,
                      "marked finished but scores are missing; treated as no result",
                      original={"team_h_score": hs, "team_a_score": as_})
                status, hs, as_ = FixtureStatus.RESULT_UNAVAILABLE, None, None
            else:
                status = FixtureStatus.FINISHED
        elif (f.get("finished_provisional") is True and _is_int(hs) and _is_int(as_)
              and isinstance(f.get("minutes"), int) and f["minutes"] >= 90
              and kickoff < as_of - PROVISIONAL_AFTER):
            # D-022: FPL sometimes leaves played matches "provisional" for a day or more.
            # After 6 hours the provisional full-time score is used and flagged; if FPL
            # later finalises a different score, the fixture is updated (flagged
            # score_changed) and the resolution is superseded, never edited.
            status = FixtureStatus.FINISHED
            issue(key, "provisional_result_used", IssueAction.FLAGGED,
                  f"{home} v {away} {hs}-{as_}: FPL still marks it provisional "
                  f"{(as_of - kickoff).total_seconds() / 3600:.0f}h after kickoff; "
                  "score used (D-022), corrected if FPL finalises a different one",
                  original={"finished": f.get("finished"), "finished_provisional": True,
                            "minutes": f["minutes"], "score": [hs, as_]})
        else:
            if kickoff < as_of - timedelta(hours=3):
                # What FPL says about a played match it has not finalised (for the log).
                pending[key] = (f"{home} v {away} ({kickoff:%a %d %b %H:%M} UTC: "
                                f"started={f.get('started')}, "
                                f"finished_provisional={f.get('finished_provisional')}, "
                                f"minutes={f.get('minutes')}, score={hs}-{as_})")
            hs = as_ = None
            status = (FixtureStatus.SCHEDULED if kickoff > as_of
                      else FixtureStatus.RESULT_UNAVAILABLE)
        pair = (home, away)
        if pair in seen:
            raise DataValidationError(f"fpl: duplicate fixture {home} v {away}")
        seen[pair] = key
        event = f.get("event")
        records.append(MatchRecord(
            competition=competition, season=season, provider=PROVIDER, provider_key=key,
            home_team_id=home, away_team_id=away,
            round=f"Matchday {event}" if isinstance(event, int) else None,
            kickoff_date=local.date(), kickoff_local_time=local.time().replace(tzinfo=None),
            kickoff_utc=kickoff, status=status, home_goals=hs, away_goals=as_,
        ))

    unavailable = [r for r in records if r.status is FixtureStatus.RESULT_UNAVAILABLE
                   and r.kickoff_utc and r.kickoff_utc < as_of - timedelta(hours=3)]
    if unavailable:
        examples = "; ".join(pending[r.provider_key] for r in unavailable
                             if r.provider_key in pending)
        issue(None, "results_missing", IssueAction.FLAGGED,
              f"{len(unavailable)} fixtures kicked off more than 3 hours before "
              f"{as_of.isoformat()} without a final result: {examples}"[:2000])
    return ParsedSeason(competition=competition, season=season, provider=PROVIDER,
                        source_name="Fantasy Premier League", matches=records, issues=issues)


# ----------------------------------------------------------------------------- team news

STATUSES = {"a", "d", "i", "s", "u", "n"}   # available, doubtful, injured, suspended,
                                             # unavailable (left/loan), not eligible


def _clean_text(v, limit: int) -> str:
    """FPL news is free text written by a third party: untrusted. Keep printable
    characters only, collapse spaces, cap the length."""
    if not isinstance(v, str):
        return ""
    s = "".join(ch if ch.isprintable() else " " for ch in v)
    return " ".join(s.split())[:limit]


def parse_availability(boot: dict, teams: list[dict]) -> list[dict]:
    """Players' availability from /bootstrap-static/ ``elements``. Pure: no I/O.
    Malformed players are skipped (counted by the caller), never guessed."""
    if not isinstance(boot, dict) or not isinstance(boot.get("elements"), list):
        raise DataValidationError("fpl /bootstrap-static/: no elements list")
    names = {t["id"]: t["name"] for t in teams}
    out = []
    for e in boot["elements"]:
        if not isinstance(e, dict):
            continue
        pid, team, status = e.get("id"), e.get("team"), e.get("status")
        minutes = e.get("minutes")
        name = _clean_text(e.get("web_name"), 60)
        chance = e.get("chance_of_playing_next_round")
        if (not _is_int(pid) or not 0 < pid < 10_000_000 or team not in names
                or status not in STATUSES or not _is_int(minutes)
                or not 0 <= minutes <= 10_000 or not name):
            continue
        if chance is not None and not (_is_int(chance) and 0 <= chance <= 100):
            chance = None
        added = None
        if isinstance(e.get("news_added"), str):
            try:
                added = _utc(e["news_added"])
            except ValueError:
                added = None
        out.append({"player_key": str(pid), "player_name": name, "team": names[team],
                    "status": status, "chance_next": chance,
                    "news": _clean_text(e.get("news"), 200), "news_added": added,
                    "minutes": minutes})
    return out
