"""Health check: is Soren's backend doing its job? Read-only.

Fails (non-zero exit in the CLI) when something needs a human:
  * the current-season download is stale or a played match has no result;
  * a daily job has not succeeded recently, or its last run failed;
  * a match kicking off in the next 48 hours has no live forecast from some model;
  * a finished match with live forecasts has not been resolved within 12 hours;
  * two sources report different final scores for the same match this season;
  * the Telegram bot, once it has run, has not polled successfully for 3 hours.
Model abstentions are reported but do not fail the check.
Each check reports plain-language detail, so the run log explains itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from soren.db.repository import source_disagreements
from soren.live.forecast import MIN_LEAD, freshness

JOBS = ("ingest_current", "resolve", "forecast_live")


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


def run_health(conn, competition: str, season: str, model_ids: list[str], *,
               now: datetime | None = None, max_job_age: timedelta = timedelta(hours=36),
               horizon: timedelta = timedelta(hours=48),
               resolve_grace: timedelta = timedelta(hours=12),
               bot_max_age: timedelta = timedelta(hours=3)) -> list[Check]:
    now = now or conn.execute("select now() as t").fetchone()["t"]
    checks: list[Check] = []

    stale = freshness(conn, competition, season, now)
    checks.append(Check("data fresh", not stale, "; ".join(stale) or "results up to date"))

    for job in JOBS:
        name = f"{job}:{competition}"
        last_ok = conn.execute(
            "select max(finished_at) as t from soren.agent_runs "
            "where job=%s and status='succeeded'", (name,)).fetchone()["t"]
        last = conn.execute(
            "select status, error_kind, started_at from soren.agent_runs where job=%s "
            "and status <> 'running' order by started_at desc limit 1", (name,)).fetchone()
        if last_ok is None:
            checks.append(Check(f"job {job}", False, "has never succeeded"))
        elif now - last_ok > max_job_age:
            checks.append(Check(f"job {job}", False,
                                f"last success {last_ok:%Y-%m-%d %H:%M} UTC, more than "
                                f"{int(max_job_age.total_seconds() // 3600)} hours ago"))
        elif last and last["status"] == "failed":
            checks.append(Check(f"job {job}", False,
                                f"last run failed ({last['error_kind'] or 'error'}) at "
                                f"{last['started_at']:%Y-%m-%d %H:%M} UTC"))
        else:
            checks.append(Check(f"job {job}", True,
                                f"last success {last_ok:%Y-%m-%d %H:%M} UTC"))

    # The Telegram bot (D-017) is checked only once it has run at least once, so a
    # deployment without the bot stays healthy. One failed poll is not an alarm (Telegram
    # or GitHub hiccups happen); three hours without a successful poll is.
    bot = conn.execute(
        "select max(finished_at) filter (where status='succeeded') as ok, count(*) as n "
        "from soren.agent_runs where job='telegram_poll'").fetchone()
    if bot["n"]:
        if bot["ok"] is None or now - bot["ok"] > bot_max_age:
            when = f"{bot['ok']:%Y-%m-%d %H:%M} UTC" if bot["ok"] else "never"
            checks.append(Check("telegram bot", False, f"last successful poll: {when}"))
        else:
            checks.append(Check("telegram bot", True,
                                f"last successful poll {bot['ok']:%Y-%m-%d %H:%M} UTC"))

    missing = conn.execute(
        """select f.id, f.home_team_id, f.away_team_id, f.kickoff_utc, m.id as model
           from soren.fixtures f cross join unnest(%s::text[]) as m(id)
           where f.competition_code=%s and f.status='scheduled'
             and f.kickoff_utc > %s and f.kickoff_utc <= %s
             and not exists (select 1 from soren.forecasts fc where fc.fixture_id=f.id
                             and fc.kind='live' and fc.model_version_id=m.id)
           order by f.kickoff_utc""",
        (model_ids, competition, now + MIN_LEAD, now + horizon)).fetchall()
    upcoming = conn.execute(
        """select count(*) as n from soren.fixtures where competition_code=%s
           and status='scheduled' and kickoff_utc > %s and kickoff_utc <= %s""",
        (competition, now + MIN_LEAD, now + horizon)).fetchone()["n"]
    if missing:
        ex = missing[0]
        checks.append(Check("forecasts in place", False,
                            f"{len(missing)} model forecast(s) missing for matches in the next "
                            f"{int(horizon.total_seconds() // 3600)} hours, e.g. "
                            f"{ex['home_team_id']} v {ex['away_team_id']} "
                            f"({ex['kickoff_utc']:%a %d %b %H:%M} UTC, {ex['model']})"))
    else:
        checks.append(Check("forecasts in place", True,
                            f"{upcoming} match(es) in the next "
                            f"{int(horizon.total_seconds() // 3600)} hours, all forecast"))
    # Abstentions are reported, not failed: a model may rightly abstain (e.g. a newly
    # promoted club early in the season). Stale-data abstentions fail "data fresh" above.
    abstained = conn.execute(
        """select count(*) as n from soren.fixtures f
           join lateral (select distinct on (model_version_id) abstained
                         from soren.forecasts where fixture_id=f.id and kind='live'
                         order by model_version_id, revision desc) fc on true
           where f.competition_code=%s and f.status='scheduled'
             and f.kickoff_utc > %s and f.kickoff_utc <= %s and fc.abstained""",
        (competition, now + MIN_LEAD, now + horizon)).fetchone()["n"]
    if abstained:
        checks.append(Check("abstentions", True,
                            f"{abstained} latest forecast(s) in the window are abstentions"))

    unresolved = conn.execute(
        """select count(*) as n from soren.fixtures f
           where f.competition_code=%s and f.status='finished' and f.updated_at < %s
             and exists (select 1 from soren.forecasts fc where fc.fixture_id=f.id
                         and fc.kind='live')
             and not exists (select 1 from soren.resolutions r where r.fixture_id=f.id)""",
        (competition, now - resolve_grace)).fetchone()["n"]
    checks.append(Check("results scored", not unresolved,
                        f"{unresolved} finished match(es) with forecasts not yet scored"
                        if unresolved else "every finished forecast match is scored"))
    disagree = source_disagreements(conn, competition, season)
    if disagree:
        d = disagree[0]
        checks.append(Check("sources agree", False,
                            f"{len(disagree)} match(es) where sources give different scores, "
                            f"e.g. {d['home_team_id']} v {d['away_team_id']} "
                            f"({d['kickoff_date']}): {dict(d['scores'])}"))
    else:
        checks.append(Check("sources agree", True, "no score disagreements this season"))
    return checks


def render(checks: list[Check]) -> str:
    return "\n".join(f"{'OK  ' if c.ok else 'FAIL'}  {c.name}: {c.detail}" for c in checks)
