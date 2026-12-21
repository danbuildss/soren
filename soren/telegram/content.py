"""Plain-text replies built only from Soren's database (no AI involved).

Every number shown here comes from `soren.reports.live.gather` (stored forecasts, stored
results and their scores) or from the health check. These texts are also the "facts"
the optional AI chat is allowed to restate (D-019).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from soren.reports.live import FAMILY_LABEL, ORDER, _by_fixture, _pct
from soren.telegram import look

DISCLAIMER = "Statistical forecast for research, not betting advice."
HELP = (
    "Soren — Premier League forecasts from statistics only (no news, injuries or "
    "line-ups).\n\n"
    "/today — the next matches and each model's chances\n"
    "/match <team> — one team's next match and last result\n"
    "/performance — how accurate the forecasts have been\n"
    "/status — is everything running\n"
    "/sources — where the data comes from\n"
    "/help — this list\n\n"
    "You can also just type a question, e.g. \"what are Arsenal's chances this weekend?\"")


def _tz(tz: str | ZoneInfo) -> ZoneInfo:
    return tz if isinstance(tz, ZoneInfo) else ZoneInfo(tz)


def _when(dt: datetime, tz) -> str:
    return f"{dt.astimezone(_tz(tz)):%a %d %b %H:%M}"


def _model_lines(by: dict) -> list[str]:
    out = []
    for fam in ORDER:
        r = by.get(fam)
        if r is None:
            continue
        label = FAMILY_LABEL.get(fam, fam)
        if r["abstained"]:
            out.append(f"  {label}: no forecast ({r['abstain_reason'] or 'abstained'})")
        else:
            out.append(f"  {label}: home {_pct(r['p_home'])}, draw {_pct(r['p_draw'])}, "
                       f"away {_pct(r['p_away'])}")
    dc = by.get("dixon-coles")
    mk = dc["markets"] if dc and not dc["abstained"] and dc["markets"] else {}
    extra = []
    if "exp_goals" in mk:
        extra.append(f"expected goals {mk['exp_goals'][0]:.1f}-{mk['exp_goals'][1]:.1f}")
    if mk.get("over_2_5") is not None:
        extra.append(f"over 2.5 goals {_pct(mk['over_2_5'])}")
    if mk.get("btts") is not None:
        extra.append(f"both teams score {_pct(mk['btts'])}")
    if extra:
        out.append("  Dixon-Coles also: " + ", ".join(extra))
    return out


def _fixture_block(fx: dict, by: dict, tz) -> list[str]:
    return [f"{_when(fx['kickoff_utc'], tz)} (UK) — {fx['home']} v {fx['away']}",
            *_model_lines(by)]


def _result_line(fx: dict, by: dict, tz) -> str:
    chances = [f"{FAMILY_LABEL.get(f, f)} {_pct(by[f]['p_actual'])}" for f in ORDER
               if f in by and not by[f]["abstained"]]
    return (f"{fx['kickoff_utc'].astimezone(_tz(tz)):%a %d %b}: {fx['home']} "
            f"{fx['home_goals']}-{fx['away_goals']} {fx['away']}"
            + (f" (chance given to this result: {', '.join(chances)})" if chances else ""))


def next_matches(d: dict, tz, limit: int = 10) -> list[tuple[dict, dict]]:
    """Matches on the next match day: everything kicking off within 4 days of the first
    upcoming match (a Premier League round spans Friday to Monday)."""
    fixtures = _by_fixture(d["upcoming"])
    if not fixtures:
        return []
    first = fixtures[0][0]["kickoff_utc"]
    return [(fx, by) for fx, by in fixtures
            if fx["kickoff_utc"] - first <= timedelta(days=4)][:limit]


def render_today(d: dict, tz) -> str:
    fixtures = next_matches(d, tz)
    if not fixtures:
        return "No forecasts are stored for upcoming matches yet."
    L = ["Next matches — chances of home win / draw / away win:", ""]
    for fx, by in fixtures:
        L += _fixture_block(fx, by, tz) + [""]
    L.append(DISCLAIMER)
    return "\n".join(L)


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s.lower().replace("-", " ")).split())


# Fan names that no data provider uses. Every provider alias in config/teams is also
# accepted ("Man City", "Spurs", "Nott'm Forest", "Wolves"...).
EXTRA_NICKNAMES = {
    "man u": "manchester-united", "mufc": "manchester-united",
    "mcfc": "manchester-city", "forest": "nottingham-forest",
    "tottenham": "tottenham-hotspur", "wolves": "wolverhampton-wanderers",
}


@lru_cache(maxsize=4)
def nicknames(competition: str = "en.1") -> dict[str, str]:
    """Normalised alias -> Soren's team name, from the team registry. Ambiguous aliases
    (one alias for two clubs) are dropped, so the user is asked instead."""
    from soren.identity import TeamRegistry

    reg = TeamRegistry.load(competition)
    seen: dict[str, set[str]] = {}
    for team in reg.teams.values():
        for alias in [team.name, *[a for v in team.providers.values() for a in v]]:
            seen.setdefault(_norm(alias), set()).add(team.name)
    for alias, tid in EXTRA_NICKNAMES.items():
        if tid in reg.teams:
            seen.setdefault(_norm(alias), set()).add(reg.teams[tid].name)
    return {a: next(iter(n)) for a, n in seen.items() if a and len(n) == 1}


def find_teams(d: dict, query: str) -> list[str]:
    """Team names (as stored) that match the query by name. No fuzzy guessing beyond a
    whole-word match, so 'city' finds every 'City' and the user is asked to choose."""
    q = _norm(query)
    if not q:
        return []
    names = {r["home"] for r in d["upcoming"] + d["recent"]} | \
            {r["away"] for r in d["upcoming"] + d["recent"]}
    exact = [n for n in names if _norm(n) == q]
    if exact:
        return exact
    nick = _safe_nicknames().get(q)
    if nick in names:
        return [nick]
    return sorted(n for n in names if re.search(rf"\b{re.escape(q)}\b", _norm(n)))


def _safe_nicknames() -> dict[str, str]:
    try:
        return nicknames()
    except Exception:   # a missing registry must never break the bot's replies
        return {}


def teams_in_text(d: dict, text: str) -> list[str]:
    t = f" {_norm(text)} "
    names = {r["home"] for r in d["upcoming"] + d["recent"]} | \
            {r["away"] for r in d["upcoming"] + d["recent"]}
    found = {n for n in names if f" {_norm(n)} " in t}
    # Nicknames ("man city", "spurs") only when no full name already matched that club.
    found |= {n for a, n in _safe_nicknames().items()
              if n in names and len(a) > 3 and f" {a} " in t}
    return sorted(found)


def render_match(d: dict, query: str, tz) -> str:
    if not query.strip():
        return "Which team? For example: /match Arsenal"
    teams = find_teams(d, query)
    if not teams:
        return f"I don't know a team called \"{query.strip()[:40]}\". Try its full name."
    if len(teams) > 1:
        return "Which one? " + ", ".join(teams)
    team = teams[0]
    L = []
    nxt = [(fx, by) for fx, by in _by_fixture(d["upcoming"]) if team in (fx["home"], fx["away"])]
    if nxt:
        L += ["Next match:", *_fixture_block(*nxt[0], tz)]
    else:
        L.append(f"No forecast is stored for {team}'s next match yet.")
    last = [(fx, by) for fx, by in _by_fixture(d["recent"]) if team in (fx["home"], fx["away"])]
    if last:
        L += ["", "Last result: " + _result_line(*last[0], tz)]
    L += ["", DISCLAIMER]
    return "\n".join(L)


def render_performance(d: dict) -> str:
    if not d["score"]:
        return ("No live forecast has been scored yet. Scores appear after the first "
                "forecast match has finished and its result is confirmed.")
    L = ["How accurate the live forecasts have been (lower is better):", ""]
    for r in sorted(d["score"], key=lambda r: ORDER.index(r["family"])
                    if r["family"] in ORDER else 99):
        L.append(f"{FAMILY_LABEL.get(r['family'], r['family'])}: {r['n']} matches, "
                 f"RPS {r['rps']:.4f}, Brier {r['brier']:.4f}, log loss {r['log_loss']:.4f}")
    L += ["", "Small samples swing a lot; the long backtest is the better guide."]
    return "\n".join(L)


def render_status(checks, d: dict) -> str:
    synced = f"{d['synced']:%Y-%m-%d %H:%M} UTC" if d["synced"] else "never"
    bad = [c for c in checks if not c.ok]
    L = ["All checks pass." if not bad else f"{len(bad)} check(s) need attention:", ""]
    L += [f"{'OK' if c.ok else 'PROBLEM'} — {c.name}: {c.detail}" for c in checks]
    L += ["", f"Results last downloaded: {synced}."]
    return "\n".join(L)


def render_sources(d: dict) -> str:
    total = len(d["sources"])
    two = sum(1 for s in d["sources"] if s["k"] >= 2)
    return "\n".join([
        "Data sources (all free and public):",
        "- FPL (the official Fantasy Premier League feed): fixtures and results, "
        "every few hours",
        "- football-data.co.uk: a second, independent copy of each result (about weekly)",
        "- OpenFootball: past seasons, used to train the models",
        "",
        f"Results used for scoring: {total}, of which {two} confirmed by two sources.",
        "No news, injuries, line-ups or bookmaker odds are used."])


def render_briefing(d: dict, tz, today: date) -> str | None:
    """Today's matches (UK date) and yesterday's results. None when there is nothing."""
    z = _tz(tz)
    todays = [(fx, by) for fx, by in _by_fixture(d["upcoming"])
              if fx["kickoff_utc"].astimezone(z).date() == today]
    yday = [(fx, by) for fx, by in _by_fixture(d["recent"])
            if fx["kickoff_utc"].astimezone(z).date() == today - timedelta(days=1)]
    if not todays and not yday:
        return None
    L = [f"Soren — {today:%A %d %B}", ""]
    if todays:
        L.append("Today's matches — chances of home win / draw / away win:")
        for fx, by in todays:
            L += _fixture_block(fx, by, tz)
        L.append("")
    if yday:
        L.append("Yesterday's results:")
        L += [_result_line(fx, by, tz) for fx, by in yday]
        L.append("")
    L.append(DISCLAIMER)
    return "\n".join(L)


def facts_text(d: dict, checks, tz, now: datetime, limit_upcoming: int = 20,
               limit_recent: int = 12) -> str:
    """Everything the AI may use, as plain text. Nothing else is sent to it."""
    z = _tz(tz)
    L = [f"Now: {now.astimezone(z):%A %d %B %Y %H:%M} UK time.",
         "Competition: English Premier League. Models: Baseline (league frequencies), Elo, "
         "Dixon-Coles. The models use statistics only, not news, injuries, line-ups or "
         "odds. Team news (from FPL, third-party text) and rest days are listed for "
         "information and are not in the models' numbers.", "",
         "UPCOMING MATCHES (kickoff UK time; chances of home win / draw / away win):"]
    up = _by_fixture(d["upcoming"])[:limit_upcoming]
    if not up:
        L.append("none stored")
    for fx, by in up:
        L += _fixture_block(fx, by, z)
        L += ["  " + look.plain(x) for x in look.context_lines(fx, d)]
    L += ["", "RECENT RESULTS (newest first; chance each model gave to the actual result):"]
    rec = _by_fixture(d["recent"])[:limit_recent]
    if not rec:
        L.append("none scored yet")
    L += [_result_line(fx, by, z) for fx, by in rec]

    L += ["", "LAST 7 DAYS ROUNDUP (Soren's own calls; quote these lines as they are):",
          *[look.plain(x) for x in look.week_lines(d, now)]]
    L += ["", "ACCURACY OF LIVE FORECASTS (lower is better):", render_performance(d), "",
          "SYSTEM STATUS:", render_status(checks, d)]
    return "\n".join(L)


__all__ = ["DISCLAIMER", "HELP", "facts_text", "find_teams", "next_matches",
           "render_briefing", "render_match", "render_performance", "render_sources",
           "render_status", "render_today", "teams_in_text"]
