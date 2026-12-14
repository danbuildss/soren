"""How Soren speaks in Telegram (D-025): its identity and the message layouts.

Every number comes from `soren.reports.live.gather` (stored forecasts, results and
Polymarket prices); this module only arranges and words them. Messages are Telegram HTML:
everything taken from data is escaped. Soren never tips, never says a bet is good, and
shows the market price only as a measurement next to its own view.
"""

from __future__ import annotations

import html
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
    L = [f"⚽ <b>{esc(fx['home'])} v {esc(fx['away'])}</b>", when, ""]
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
    if a:
        L += ["", a]
    o = _others(by, fam)
    if o:
        L.append(o)
    m = _market(fx, d.get("polymarket", {}).get(fx["id"]), p, tz)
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
    L = ["<b>SOREN · Record of live calls</b>", "", rec, "",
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
           "render_today", "render_verdict"]
