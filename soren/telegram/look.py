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
RULE = "━━━━━━━━━━━━━━━━━━"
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
    "/match &lt;team&gt; · one team's next match and last result",
    "/week · roundup of the last 7 days",
    "/record · how Soren's calls have gone",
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


def _three(fx: dict, p, indent: str = "  ") -> list[str]:
    n = _names(fx)
    return [f"{indent}{esc(n[o])}  <b>{pct(v)}</b>" for o, v in zip(OUTCOMES, p, strict=True)]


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


def _market(fx: dict, pm: dict | None, view: tuple | None, tz) -> list[str]:
    if not pm:
        return []
    when = pm["seen_at"].astimezone(_tz(tz))
    p = [pm[o] for o in OUTCOMES]
    L = [f"Polymarket ({when:%a %H:%M} UK):", *_three(fx, p)]
    if view is not None:
        gap = max(abs(a - b) for a, b in zip(view, p, strict=True))
        if gap * 100 >= MARKET_GAP:
            L.append(f"Soren and the market differ by up to {round(gap * 100)} points. "
                     "So far bookmakers' closing prices have been more accurate than Soren "
                     "(comparison as of 13 Dec 2026).")
    return L


def match_card(fx: dict, by: dict, d: dict, tz, *, show_date: bool = False) -> list[str]:
    z = _tz(tz)
    ko = fx["kickoff_utc"].astimezone(z)
    when = f"{ko:%a %d %b · %H:%M} UK" if show_date else f"{ko:%H:%M} UK"
    L = [f"⚽ <b>{esc(fx['home'])} v {esc(fx['away'])}</b>", when]
    pm = d.get("polymarket", {}).get(fx["id"])
    t = take(fx, by, pm)
    if t:
        L.append(f"🧠 <i>{t}</i>")
    L.append("")
    top = headline(by)
    if top is None:
        L.append("No forecast for this match (the models abstained).")
        return L
    fam, r = top
    p = _probs(r)
    label = "Soren's view" + ("" if fam == HEADLINE_ORDER[0] else
                              f" ({FAMILY_LABEL.get(fam, fam)})")
    L += [f"<b>{label}</b>", *_three(fx, p)]
    mk = r.get("markets") or {}
    extra = []
    if "exp_goals" in mk:
        extra.append(f"Expected goals {mk['exp_goals'][0]:.1f} – {mk['exp_goals'][1]:.1f}")
    goals = []
    if mk.get("over_2_5") is not None:
        goals.append(f"Over 2.5 goals {pct(mk['over_2_5'])}")
    if mk.get("btts") is not None:
        goals.append(f"Both score {pct(mk['btts'])}")
    if goals:
        extra.append(" · ".join(goals))
    L += [f"  {x}" for x in extra]
    a = agreement(fx, by)
    if a and a.startswith("Models disagree"):   # the take already says when they agree
        L += ["", a]
    o = _others(by, fam)
    if o:
        L.append(o)
    m = _market(fx, pm, p, tz)
    if m:
        L += ["", *m]
    return L


def result_line(fx: dict, by: dict) -> str:
    score = f"{esc(fx['home'])} {fx['home_goals']}-{fx['away_goals']} {esc(fx['away'])}"
    top = headline(by)
    if top is None:
        return f"• {score} (no forecast)"
    _, r = top
    mark = "✅" if favourite(r) == fx["outcome"] else "❌"
    return f"{mark} {score} (Soren gave this result {pct(r['p_actual'])})"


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
    since = f"{first.astimezone(_tz(tz)):%d %b %Y}"
    return (f"📈 Soren's favourite has won {right} of {total} live matches "
            f"({right / total:.0%}) since {since}.")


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
        return "🔁 Last call: " + ("right." if ok else "wrong.")
    return f"🔁 Current run: {n} {'right' if ok else 'wrong'} in a row."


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
    L = [f"📊 My favourite won {right} of {n} ({right / n:.0%})."]
    if w["best"]:
        fx, _, r, _ = w["best"]
        L.append(f"✅ Best call: {_score(fx)}. I gave that result {pct(r['p_actual'])}.")
    if w["worst"]:
        fx, _, r, _ = w["worst"]
        L.append(f"❌ Worst miss: {_score(fx)}. I gave that result {pct(r['p_actual'])}.")
    if w["priced"]:
        L.append(f"🏦 Polymarket's favourite won {w['pm_right']} of the {w['priced']} "
                 f"matches it priced; mine won {w['soren_right_priced']} of those.")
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
        L += ["", RULE, "<b>ALL RESULTS</b>",
              *[result_line(fx, by) for fx, by, _, _ in w["calls"]]]
    L += ["", f"<i>{esc(FOOTER)}</i>"]
    return "\n".join(L)


def render_briefing(d: dict, tz, today: date) -> str | None:
    """Today's matches (UK date) and yesterday's results. None when there is nothing."""
    z = _tz(tz)
    todays = [(fx, by) for fx, by in _by_fixture(d["upcoming"])
              if fx["kickoff_utc"].astimezone(z).date() == today]
    yday = [(fx, by) for fx, by in _by_fixture(d["recent"])
            if fx["kickoff_utc"].astimezone(z).date() == today - timedelta(days=1)]
    if not todays and not yday:
        return None
    L = [f"<b>SOREN · {today:%A %d %B}</b>", esc(TAGLINE)]
    if todays:
        L += ["", RULE, f"<b>TODAY · {len(todays)} match{'es' if len(todays) > 1 else ''}"
              "</b>"]
        for fx, by in todays:
            L += ["", *match_card(fx, by, d, tz)]
    if yday:
        right = sum(1 for fx, by in yday if (t := headline(by)) and
                    favourite(t[1]) == fx["outcome"])
        scored = sum(1 for _, by in yday if headline(by))
        head = f"<b>YESTERDAY · {(today - timedelta(days=1)):%a %d %b}</b>"
        if scored:
            head += f"\nSoren's favourite won {right} of {scored}."
        L += ["", RULE, head, *[result_line(fx, by) for fx, by in yday]]
    rec = record_line(d, tz)
    L += ["", RULE]
    if rec:
        L.append(rec)
    L += ["Ask me: /match &lt;team&gt; · /record · /help", f"<i>{esc(FOOTER)}</i>"]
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
    L = ["<b>SOREN · Next matches</b>"]
    for fx, by in fixtures:
        L += ["", RULE, *match_card(fx, by, d, tz, show_date=True)]
    L += ["", f"<i>{esc(FOOTER)}</i>"]
    return "\n".join(L)


def render_match(d: dict, team: str, tz) -> str:
    L = [f"<b>SOREN · {esc(team)}</b>"]
    nxt = [(fx, by) for fx, by in _by_fixture(d["upcoming"]) if team in (fx["home"], fx["away"])]
    L += ["", RULE, "<b>NEXT MATCH</b>", ""]
    if nxt:
        L += match_card(*nxt[0], d, tz, show_date=True)
    else:
        L.append(f"No forecast is stored for {esc(team)}'s next match yet.")
    last = [(fx, by) for fx, by in _by_fixture(d["recent"]) if team in (fx["home"], fx["away"])]
    if last:
        fx, by = last[0]
        L += ["", RULE, f"<b>LAST RESULT</b> · {fx['kickoff_utc'].astimezone(_tz(tz)):%a %d %b}",
              result_line(fx, by)]
    L += ["", f"<i>{esc(FOOTER)}</i>"]
    return "\n".join(L)


def render_record(d: dict, tz, limit: int = 10) -> str:
    rec = record_line(d, tz)
    if not rec:
        return ("No live call has been marked yet. Calls are marked after each match's "
                "result is confirmed.")
    s = streak_line(d)
    L = ["<b>SOREN · Record of live calls</b>", "", rec, *([s] if s else []), "",
         "A call counts as right when the result Soren rated most likely happened. "
         "Draws are rarely the favourite, so no forecaster gets most matches right.", "",
         f"<b>LAST {limit}</b>"]
    L += [result_line(fx, by) for fx, by in _by_fixture(d["recent"])[:limit]]
    L += ["", f"<i>{esc(FOOTER)}</i>"]
    return "\n".join(L)


def render_prematch(fx: dict, by: dict, d: dict, tz, minutes: int) -> str:
    L = [f"<b>SOREN · Kick-off in about {minutes} minutes</b>", "",
         *match_card(fx, by, d, tz),
         "", "Team news and line-ups are not in Soren's numbers: check them before "
         "you decide anything.", f"<i>{esc(FOOTER)}</i>"]
    return "\n".join(L)


def render_verdict(fx: dict, by: dict, d: dict, tz) -> str:
    n = _names(fx)
    L = ["<b>SOREN · Full time</b>", "",
         f"<b>{esc(fx['home'])} {fx['home_goals']}-{fx['away_goals']} {esc(fx['away'])}</b>",
         ""]
    top = headline(by)
    if top is None:
        L.append("Soren had no forecast for this match.")
    else:
        _, r = top
        fav = favourite(r)
        p = dict(zip(OUTCOMES, _probs(r), strict=True))
        happened = "a draw" if fx["outcome"] == "draw" else f"a {esc(n[fx['outcome']])} win"
        if fav == fx["outcome"]:
            L.append(f"✅ Soren called it: {happened} was its favourite ({pct(p[fav])}).")
        else:
            want = "a draw" if fav == "draw" else f"a {esc(n[fav])} win"
            L.append(f"❌ Soren missed: it favoured {want} ({pct(p[fav])}); it gave "
                     f"{happened} {pct(p[fx['outcome']])}.")
    pm = d.get("polymarket", {}).get(fx["id"])
    if pm:
        mfav = max(OUTCOMES, key=lambda o: pm[o])
        mark = "✅" if mfav == fx["outcome"] else "❌"
        who = "a draw" if mfav == "draw" else f"a {esc(n[mfav])} win"
        L.append(f"{mark} Polymarket's favourite was {who} ({pct(pm[mfav])}).")
    rec = record_line(d, tz)
    if rec:
        L += ["", rec]
    L.append(f"<i>{esc(FOOTER)}</i>")
    return "\n".join(L)


__all__ = ["HELP", "IDENTITY", "esc", "match_card", "next_matches", "record",
           "render_briefing", "render_match", "render_prematch", "render_record",
           "render_today", "render_verdict", "render_week", "take", "week", "week_lines"]
