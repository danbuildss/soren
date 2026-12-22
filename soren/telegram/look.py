"""How Soren speaks in Telegram (D-025, D-026): its identity and the message layouts.

Every number comes from `soren.reports.live.gather` (stored forecasts, results and
Polymarket prices); this module only arranges and words them. Messages are Telegram HTML:
everything taken from data is escaped. Soren never tips, never says a bet is good, and
shows the market price only as a measurement next to its own view.
"""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from soren.reports.live import FAMILY_LABEL, _by_fixture

IDENTITY = ("Soren is a calm, honest football analyst. Numbers first. It says how sure "
            "it is, admits its misses and keeps score of its own calls. It never tips "
            "and never tells you to bet.")
TAGLINE = "Your football analyst. Numbers first, no tips."
FOOTER = "Statistics for research, not betting advice."
# Headline model: the most accurate in the backtest against bookmakers (log loss
# Dixon-Coles 0.9713, Elo 0.9727, Baseline 1.0654; 4,276 matches, as of 2026-12-13).
# If it has no forecast for a match, the next one is used and named.
HEADLINE_ORDER = ["dixon-coles", "elo", "league-frequency"]
OUTCOMES = ("home", "draw", "away")
# Model agreement: the largest gap, in percentage points, between models on any outcome.
CLOSE, ROUGH = 5, 10
MARKET_GAP = 10  # points between Soren and Polymarket worth pointing out

HELP = "\n".join([
    "<b>SOREN</b>",
    html.escape(IDENTITY), "",
    "<b>Ask me</b>",
    "/today · the next matches",
    "/match · pick a match from the list",
    "/match &lt;team&gt; · e.g. /match Man City, /match Spurs",
    "/week · roundup of the last 7 days",
    "/record · how Soren's calls have gone",
    "/paper &lt;team&gt; win &lt;$&gt; · a paper position, e.g. /paper Arsenal win 10",
    "/paper · open paper positions · /papers · all results",
    "/performance · accuracy scores",
    "/status · is everything running",
    "/sources · where the data comes from", "",
    "Or just type a question, e.g. \"what are Arsenal's chances this weekend?\"", "",
    "<b>Messages I send</b>",
    "• A morning briefing on match days",
    "• A note about 1 hour before each kick-off",
    "• A verdict after each match", "",
    html.escape(FOOTER)])


def plain(s: str) -> str:
    """Telegram HTML to plain text (for the AI's facts)."""
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def esc(s) -> str:
    return html.escape(str(s), quote=False)


def _tz(tz) -> ZoneInfo:
    return tz if isinstance(tz, ZoneInfo) else ZoneInfo(tz)


def pct(x) -> str:
    return "—" if x is None else f"{float(x) * 100:.0f}%"


def _probs(r: dict) -> tuple[float, float, float]:
    return float(r["p_home"]), float(r["p_draw"]), float(r["p_away"])


def headline(by: dict) -> tuple[str, dict] | None:
    for fam in HEADLINE_ORDER:
        r = by.get(fam)
        if r is not None and not r["abstained"] and r.get("p_home") is not None:
            return fam, r
    return None


def favourite(r: dict) -> str:
    p = _probs(r)
    return OUTCOMES[p.index(max(p))]


def _names(fx: dict) -> dict:
    return {"home": fx["home"], "draw": "Draw", "away": fx["away"]}


def agreement(fx: dict, by: dict) -> str | None:
    rows = [r for r in by.values() if not r["abstained"] and r.get("p_home") is not None]
    if len(rows) < 2:
        return None
    gaps = []
    for i, o in enumerate(OUTCOMES):
        vals = [_probs(r)[i] for r in rows]
        gaps.append((max(vals) - min(vals), o, min(vals), max(vals)))
    gap, o, lo, hi = max(gaps)
    pts = round(gap * 100)
    if pts < CLOSE:
        return "Models agree closely."
    if pts < ROUGH:
        return f"Models roughly agree (within {pts} points)."
    who = "a draw" if o == "draw" else esc(_names(fx)[o])
    return f"Models disagree on {who}: {pct(lo)} to {pct(hi)}. Treat this one with care."


def _spread(by: dict) -> int | None:
    rows = [r for r in by.values() if not r["abstained"] and r.get("p_home") is not None]
    if len(rows) < 2:
        return None
    return round(max(max(v) - min(v) for v in zip(*(_probs(r) for r in rows),
                                                   strict=True)) * 100)


def take(fx: dict, by: dict, pm: dict | None = None) -> str | None:
    """Soren's one-line read of a match (D-026), worded by fixed rules from the stored
    numbers: no AI and no new number. Thresholds follow soren/soul/STYLE.md."""
    top = headline(by)
    if top is None:
        return None
    p = dict(zip(OUTCOMES, _probs(top[1]), strict=True))
    fav = max(OUTCOMES, key=lambda o: p[o])
    team = esc(_names(fx)[fav])
    if fav == "draw":
        parts = ["Tight: a draw is the likeliest single result."]
    elif p[fav] >= 0.60:
        parts = [f"{team} clear favourites."]
    elif p[fav] >= 0.45:
        parts = [f"{team} favoured."]
    else:
        parts = [f"Open game, {team} slightly ahead."]
    spread = _spread(by)
    if spread is not None:
        parts.append("Models agree." if spread < CLOSE else
                     "Models roughly agree." if spread < ROUGH else "Models split.")
    if pm:
        mfav = max(OUTCOMES, key=lambda o: pm[o])
        diff = pm[fav] - p[fav]
        if mfav != fav:
            who = "a draw" if mfav == "draw" else esc(_names(fx)[mfav])
            parts.append(f"Polymarket favours {who}.")
        elif diff >= 0.05:
            parts.append("Polymarket a bit keener.")
        elif diff <= -0.05:
            parts.append("Polymarket less sure.")
        else:
            parts.append("Polymarket agrees.")
    return " ".join(parts)


def _others(by: dict, top: str) -> str | None:
    parts = []
    for fam in ("elo", "league-frequency", "dixon-coles"):
        r = by.get(fam)
        if fam == top or r is None or r["abstained"]:
            continue
        p = _probs(r)
        parts.append(f"{FAMILY_LABEL.get(fam, fam)} {'/'.join(pct(x)[:-1] for x in p)}")
    return "Other models (home/draw/away %): " + " · ".join(parts) if parts else None


def short(name: str, n: int = 11) -> str:
    return name if len(name) <= n else name[:n - 1] + "…"


def bar(p: float, width: int = 10) -> str:
    filled = min(width, max(0, round(p * width)))
    return "█" * filled + "░" * (width - filled)


def bars(fx: dict, p) -> str:
    """Three aligned bars in a monospace block (Telegram <pre>)."""
    n = _names(fx)
    rows = [f"{esc(short(n[o])):<11} {bar(v)} {pct(v):>4}"
            for o, v in zip(OUTCOMES, p, strict=True)]
    return "<pre>" + "\n".join(rows) + "</pre>"


def _market(fx: dict, pm: dict | None, view: tuple | None, tz) -> list[str]:
    if not pm:
        return []
    when = pm["seen_at"].astimezone(_tz(tz))
    p = [pm[o] for o in OUTCOMES]
    L = [f"<b>Polymarket</b> {' · '.join(pct(x) for x in p)}  <i>({when:%a %H:%M})</i>"]
    if view is not None:
        gap = max(abs(a - b) for a, b in zip(view, p, strict=True))
        if gap * 100 >= MARKET_GAP:
            L.append(f"I differ from the market by up to {round(gap * 100)} points. So far "
                     "the markets have been more accurate than me (as of 15 Dec 2026).")
    return L


def match_card(fx: dict, by: dict, d: dict, tz, *, show_date: bool = False,
               detail: bool = False) -> list[str]:
    """The full card for one match: take, bars, goals, market (D-025, D-026)."""
    z = _tz(tz)
    ko = fx["kickoff_utc"].astimezone(z)
    when = f"{ko:%a %d %b · %H:%M}" if show_date else f"{ko:%H:%M}"
    L = [f"⚽ <b>{esc(fx['home'])} v {esc(fx['away'])}</b>  <i>{when}</i>"]
    pm = d.get("polymarket", {}).get(fx["id"])
    top = headline(by)
    if top is None:
        L.append("No forecast for this match (the models abstained).")
        return L
    fam, r = top
    t = take(fx, by, pm)
    if t:
        L.append(f"<i>{t}</i>")
    p = _probs(r)
    L.append(bars(fx, p))
    if fam != HEADLINE_ORDER[0]:
        L.append(f"<i>({FAMILY_LABEL.get(fam, fam)} model; the main one abstained)</i>")
    mk = r.get("markets") or {}
    goals = []
    if "exp_goals" in mk:
        goals.append(f"xG {mk['exp_goals'][0]:.1f}–{mk['exp_goals'][1]:.1f}")
    if mk.get("over_2_5") is not None:
        goals.append(f"Over 2.5 {pct(mk['over_2_5'])}")
    if mk.get("btts") is not None:
        goals.append(f"Both score {pct(mk['btts'])}")
    if goals:
        L.append(" · ".join(goals))
    a = agreement(fx, by)
    if a and a.startswith("Models disagree"):   # the take already says when they agree
        L.append(a)
    L += _market(fx, pm, p, tz)
    if detail:
        o = _others(by, fam)
        if o:
            L.append(f"<i>{o}</i>")
        L += context_lines(fx, d)
    return L


STATUS_WORD = {"i": "out", "s": "suspended", "d": "doubtful"}


def _player(r: dict) -> str:
    """'Saka (out: Hamstring injury)', 'Rice (doubtful, 50%)'. News text is untrusted."""
    word = STATUS_WORD.get(r["status"], "doubtful")
    if r["status"] == "d" and r.get("chance_next") is not None:
        word = f"doubtful, {r['chance_next']}%"
    why = (r.get("news") or "").split(" - ")[0].strip()[:40]
    if why and r["status"] != "d":
        word = f"{word}: {why}"
    return f"{esc(r['player_name'])} ({esc(word)})"


def team_news(fx: dict, d: dict, per_team: int = 4) -> list[str]:
    """Regular players listed as out, suspended or doubtful by FPL (D-029)."""
    tn = d.get("team_news") or {}
    if "home_team_id" not in fx:
        return []
    L = []
    for side in ("home", "away"):
        rows = tn.get(fx[f"{side}_team_id"], [])
        if rows:
            names = ", ".join(_player(r) for r in rows[:per_team])
            more = f" +{len(rows) - per_team} more" if len(rows) > per_team else ""
            L.append(f"{esc(fx[side])}: {names}{more}")
    if not L:
        return ["<b>Team news</b> (FPL): no regular starter listed as out or doubtful."]
    return ["<b>Team news</b> (FPL, not in my numbers):", *L]


def rest_line(fx: dict) -> str | None:
    """Days since each team's last league match (D-029). Cups and Europe not counted."""
    if fx.get("home_last") is None or fx.get("away_last") is None:
        return None
    days = [(fx["kickoff_utc"] - fx[f"{s}_last"]).days for s in ("home", "away")]
    return (f"Rest: {esc(fx['home'])} {days[0]} days · {esc(fx['away'])} {days[1]} days "
            "<i>(league games only; cups and Europe not counted)</i>")


def context_lines(fx: dict, d: dict) -> list[str]:
    r = rest_line(fx)
    return [*([r] if r else []), *team_news(fx, d)]


def _fav_line(fx: dict, fav: str, v: float) -> str:
    """'<b>Arsenal 52%</b> v Chelsea', or 'Everton v Wolves · <b>Draw 34%</b>'."""
    h, a = esc(fx["home"]), esc(fx["away"])
    if fav == "home":
        return f"<b>{h} {pct(v)}</b> v {a}"
    if fav == "away":
        return f"{h} v <b>{a} {pct(v)}</b>"
    return f"{h} v {a} · <b>Draw {pct(v)}</b>"


def teaser(fx: dict, by: dict, tz) -> str:
    """One line per match for lists: time, teams, Soren's favourite in bold."""
    ko = fx["kickoff_utc"].astimezone(_tz(tz))
    top = headline(by)
    if top is None:
        return f"{ko:%H:%M} · {esc(fx['home'])} v {esc(fx['away'])} · no forecast"
    r = top[1]
    fav = favourite(r)
    v = dict(zip(OUTCOMES, _probs(r), strict=True))[fav]
    mark = " 🔥" if fav != "draw" and v >= 0.60 else (" · models split"
                                                     if (_spread(by) or 0) >= ROUGH else "")
    return f"{ko:%H:%M} · {_fav_line(fx, fav, v)}{mark}"


def _picks(fixtures: list[tuple[dict, dict]]) -> list[str]:
    """The surest call and the most open match of a list (one line each)."""
    rated = []
    for fx, by in fixtures:
        top = headline(by)
        if top is not None:
            fav = favourite(top[1])
            rated.append((dict(zip(OUTCOMES, _probs(top[1]), strict=True))[fav], fav, fx))
    if len(rated) < 2:
        return []
    v, fav, fx = max(rated, key=lambda x: x[0])
    L = [f"<b>Surest:</b> {_fav_line(fx, fav, v)}"]
    v, fav, fx = min(rated, key=lambda x: x[0])
    L.append(f"<b>Most open:</b> {esc(fx['home'])} v {esc(fx['away'])}, no result "
             f"above {pct(v)}")
    return L


def result_line(fx: dict, by: dict) -> str:
    score = _score(fx)
    top = headline(by)
    if top is None:
        return f"• {score} · no forecast"
    _, r = top
    mark = "✅" if favourite(r) == fx["outcome"] else "❌"
    return f"{mark} {score} · I gave it {pct(r['p_actual'])}"


def record(d: dict) -> tuple[int, int, datetime | None]:
    """Live calls: how often the headline model's favourite happened."""
    right = total = 0
    first = None
    for fx, by in _by_fixture(d["recent"]):
        top = headline(by)
        if top is None:
            continue
        total += 1
        right += favourite(top[1]) == fx["outcome"]
        first = fx["kickoff_utc"] if first is None else min(first, fx["kickoff_utc"])
    return right, total, first


def record_line(d: dict, tz) -> str | None:
    right, total, first = record(d)
    if not total:
        return None
    since = f"{first.astimezone(_tz(tz)):%d %b}"
    return (f"<b>Record:</b> my favourite won {right} of {total} "
            f"({right / total:.0%}) since {since}")


def kept_line(d: dict, tz) -> str | None:
    """D-029: every call counts. The ledger refuses edits and deletions (migration 0002)."""
    _, total, first = record(d)
    if not total:
        return None
    return (f"All {total} calls since {first.astimezone(_tz(tz)):%d %b} are counted, "
            "misses included. Each forecast is saved before kick-off, and the database "
            "refuses any edit or deletion, so nothing can be hidden afterwards.")


def _scored(d: dict) -> list[tuple[dict, dict, dict, bool]]:
    """Resolved matches with a headline forecast, newest first: (fixture, models,
    headline row, whether Soren's favourite happened)."""
    out = []
    for fx, by in _by_fixture(d["recent"]):
        top = headline(by)
        if top is not None:
            out.append((fx, by, top[1], favourite(top[1]) == fx["outcome"]))
    return out


def streak(d: dict) -> tuple[bool, int] | None:
    """The current run of right (True) or wrong (False) calls, newest first."""
    calls = _scored(d)
    if not calls:
        return None
    first = calls[0][3]
    n = 0
    for *_, ok in calls:
        if ok != first:
            break
        n += 1
    return first, n


def streak_line(d: dict) -> str | None:
    s = streak(d)
    if s is None:
        return None
    ok, n = s
    if n == 1:
        return "<b>Last call:</b> " + ("right." if ok else "wrong.")
    return f"<b>Current run:</b> {n} {'right' if ok else 'wrong'} in a row."


def _score(fx: dict) -> str:
    return f"{esc(fx['home'])} {fx['home_goals']}-{fx['away_goals']} {esc(fx['away'])}"


def week(d: dict, now: datetime, days: int = 7) -> dict | None:
    """Roundup of resolved matches that kicked off in the last `days` days (D-026)."""
    since = now - timedelta(days=days)
    calls = [c for c in _scored(d) if since <= c[0]["kickoff_utc"] <= now]
    if not calls:
        return None
    hits = [c for c in calls if c[3]]
    misses = [c for c in calls if not c[3]]
    pm = d.get("polymarket", {})
    priced = [c for c in calls if c[0]["id"] in pm]
    pm_right = sum(1 for c in priced
                   if max(OUTCOMES, key=lambda o, i=c[0]["id"]: pm[i][o]) == c[0]["outcome"])
    return {
        "since": since, "now": now, "calls": calls, "right": len(hits),
        # Best call: the right call Soren was surest of; worst miss: the result Soren
        # gave the smallest chance.
        "best": max(hits, key=lambda c: float(c[2]["p_actual"])) if hits else None,
        "worst": min(misses, key=lambda c: float(c[2]["p_actual"])) if misses else None,
        "priced": len(priced), "pm_right": pm_right,
        "soren_right_priced": sum(1 for c in priced if c[3]),
    }


def week_lines(d: dict, now: datetime) -> list[str]:
    w = week(d, now)
    if w is None:
        return ["No match with a forecast was resolved in the last 7 days."]
    n, right = len(w["calls"]), w["right"]
    L = [f"My favourite won {right} of {n} ({right / n:.0%})."]
    if w["best"]:
        fx, _, r, _ = w["best"]
        L.append(f"<b>Best call:</b> {_score(fx)}. I gave that result {pct(r['p_actual'])}.")
    if w["worst"]:
        fx, _, r, _ = w["worst"]
        L.append(f"<b>Worst miss:</b> {_score(fx)}. I gave that result {pct(r['p_actual'])}.")
    if w["priced"]:
        n = w["priced"]
        L.append(f"On the {n} match{'es' if n > 1 else ''} Polymarket priced, its "
                 f"favourite won {w['pm_right']} and mine won {w['soren_right_priced']}.")
    s = streak_line(d)
    if s:
        L.append(s)
    return L


def render_week(d: dict, tz, now: datetime | None = None) -> str:
    z = _tz(tz)
    now = now or d["now"]
    w = week(d, now)
    L = ["<b>SOREN · Last 7 days</b>",
         f"{(now - timedelta(days=7)).astimezone(z):%a %d %b} – {now.astimezone(z):%a %d %b}",
         "", *week_lines(d, now)]
    if w:
        L += ["", "<b>All results</b>",
              *[result_line(fx, by) for fx, by, _, _ in w["calls"]]]
    L += _footer()
    return "\n".join(L)


def _footer(*extra: str) -> list[str]:
    return ["", *extra, "Ask: /match &lt;team&gt; · /week · /help",
            f"<i>{esc(FOOTER)}</i>"]


def render_briefing(d: dict, tz, today: date) -> str | None:
    """Today's matches (UK date) and yesterday's results. None when there is nothing."""
    z = _tz(tz)
    todays = [(fx, by) for fx, by in _by_fixture(d["upcoming"])
              if fx["kickoff_utc"].astimezone(z).date() == today]
    yday = [(fx, by) for fx, by in _by_fixture(d["recent"])
            if fx["kickoff_utc"].astimezone(z).date() == today - timedelta(days=1)]
    if not todays and not yday:
        return None
    L = [f"<b>SOREN · {today:%A %d %B}</b>", f"<i>{esc(TAGLINE)}</i>"]
    if todays:
        n = len(todays)
        L += ["", f"<b>TODAY · {n} match{'es' if n > 1 else ''}</b>", *_picks(todays), "",
              *[teaser(fx, by, tz) for fx, by in todays]]
    if yday:
        right = sum(1 for fx, by in yday if (t := headline(by)) and
                    favourite(t[1]) == fx["outcome"])
        scored = sum(1 for _, by in yday if headline(by))
        head = "<b>YESTERDAY</b>"
        if scored:
            head += f" · my favourite won {right} of {scored}"
        L += ["", head, *[result_line(fx, by) for fx, by in yday]]
    extra = [x for x in (record_line(d, tz), streak_line(d)) if x]
    L += _footer(*extra)
    return "\n".join(L)


def next_matches(d: dict, limit: int = 10) -> list[tuple[dict, dict]]:
    """Matches on the next match day: everything within 4 days of the first upcoming one
    (a Premier League round spans Friday to Monday)."""
    fixtures = _by_fixture(d["upcoming"])
    if not fixtures:
        return []
    first = fixtures[0][0]["kickoff_utc"]
    return [(fx, by) for fx, by in fixtures
            if fx["kickoff_utc"] - first <= timedelta(days=4)][:limit]


def render_today(d: dict, tz) -> str:
    fixtures = next_matches(d)
    if not fixtures:
        return "No forecasts are stored for upcoming matches yet."
    z = _tz(tz)
    L = ["<b>SOREN · Next matches</b>", "🔥 = strong favourite"]
    picks = _picks(fixtures)
    if picks:
        L += ["", *picks]
    day = None
    for fx, by in fixtures:
        k = fx["kickoff_utc"].astimezone(z).date()
        if k != day:
            day = k
            L += ["", f"<b>{k:%a %d %b}</b>"]
        L.append(teaser(fx, by, tz))
    L += _footer("Full card with chances and goals: /match &lt;team&gt;")
    return "\n".join(L)


def render_match(d: dict, team: str, tz) -> str:
    L = [f"<b>SOREN · {esc(team)}</b>", ""]
    nxt = [(fx, by) for fx, by in _by_fixture(d["upcoming"]) if team in (fx["home"], fx["away"])]
    if nxt:
        L += match_card(*nxt[0], d, tz, show_date=True, detail=True)
    else:
        L.append(f"No forecast is stored for {esc(team)}'s next match yet.")
    last = [(fx, by) for fx, by in _by_fixture(d["recent"]) if team in (fx["home"], fx["away"])]
    if last:
        fx, by = last[0]
        L += ["", f"<b>Last result</b> · {fx['kickoff_utc'].astimezone(_tz(tz)):%a %d %b}",
              result_line(fx, by)]
    L += ["", f"<i>{esc(FOOTER)}</i>"]
    return "\n".join(L)


def render_pick(d: dict, tz) -> str:
    """/match on its own: the next matches as tappable shortcuts (/m1, /m2 ...)."""
    fixtures = next_matches(d)
    if not fixtures:
        return "No forecasts are stored for upcoming matches yet."
    z = _tz(tz)
    L = ["<b>SOREN · Pick a match</b>", "Tap one, or type /match &lt;team&gt;.", ""]
    for i, (fx, _) in enumerate(fixtures, 1):
        ko = fx["kickoff_utc"].astimezone(z)
        L.append(f"/m{i}  {esc(fx['home'])} v {esc(fx['away'])}  <i>{ko:%a %H:%M}</i>")
    return "\n".join(L)


def render_pick_one(d: dict, n: int, tz) -> str:
    fixtures = next_matches(d)
    if not 1 <= n <= len(fixtures):
        return "That match is no longer in the list. Send /match to see it again."
    fx, by = fixtures[n - 1]
    L = ["<b>SOREN · Match</b>", "", *match_card(fx, by, d, tz, show_date=True, detail=True),
         "", f"<i>{esc(FOOTER)}</i>"]
    return "\n".join(L)


def render_record(d: dict, tz, limit: int = 10) -> str:
    rec = record_line(d, tz)
    if not rec:
        return ("No live call has been marked yet. Calls are marked after each match's "
                "result is confirmed.")
    s = streak_line(d)
    L = ["<b>SOREN · My record</b>", "", rec, *([s] if s else []), "",
         f"<i>{kept_line(d, tz)}</i>", "",
         "<i>A call is right when the result I rated most likely happened. Draws are "
         "rarely the favourite, so no forecaster gets most matches right.</i>", "",
         f"<b>Last {limit}</b>"]
    L += [result_line(fx, by) for fx, by in _by_fixture(d["recent"])[:limit]]
    L += _footer()
    return "\n".join(L)


def render_prematch(fx: dict, by: dict, d: dict, tz, minutes: int) -> str:
    L = [f"<b>Kick-off in about {minutes} minutes</b>", "",
         *match_card(fx, by, d, tz), *context_lines(fx, d),
         "", "Line-ups and team news are not in my numbers: check the line-ups first.",
         f"<i>{esc(FOOTER)}</i>"]
    return "\n".join(L)


def render_verdict(fx: dict, by: dict, d: dict, tz) -> str:
    n = _names(fx)
    L = [f"<b>Full time · {_score(fx)}</b>", ""]
    top = headline(by)
    if top is None:
        L.append("I had no forecast for this match.")
    else:
        _, r = top
        fav = favourite(r)
        p = dict(zip(OUTCOMES, _probs(r), strict=True))
        happened = "a draw" if fx["outcome"] == "draw" else f"a {esc(n[fx['outcome']])} win"
        if fav == fx["outcome"]:
            L.append(f"✅ <b>Called it.</b> {happened[0].upper() + happened[1:]} was my "
                     f"favourite ({pct(p[fav])}).")
        else:
            want = "a draw" if fav == "draw" else f"a {esc(n[fav])} win"
            L.append(f"❌ <b>I missed this one.</b> I favoured {want} ({pct(p[fav])}) and "
                     f"gave {happened} {pct(p[fx['outcome']])}.")
    pm = d.get("polymarket", {}).get(fx["id"])
    if pm:
        mfav = max(OUTCOMES, key=lambda o: pm[o])
        mark = "✅" if mfav == fx["outcome"] else "❌"
        who = "a draw" if mfav == "draw" else f"a {esc(n[mfav])} win"
        L.append(f"{mark} Polymarket's favourite was {who} ({pct(pm[mfav])}).")
    extra = [x for x in (record_line(d, tz), streak_line(d)) if x]
    if extra:
        L += ["", *extra]
    L.append(f"<i>{esc(FOOTER)}</i>")
    return "\n".join(L)


__all__ = ["HELP", "IDENTITY", "esc", "match_card", "next_matches", "record",
           "render_briefing", "render_match", "render_prematch", "render_record",
           "render_today", "render_verdict", "render_week", "take", "week", "week_lines"]
