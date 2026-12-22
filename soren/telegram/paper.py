"""Paper positions (D-028, approved by Dan 2026-12-22): "if I had placed this on Polymarket".

Paper only: no money, no account, no orders. Dan opens a position himself, e.g.
`/paper Arsenal win 10`; Soren never opens one and gives no stake advice.

* Entry price: Polymarket's best ask for that outcome, read once from the public order
  book when the command arrives and stored with its snapshot. If that read fails, the
  latest stored price is used only if it is at most 30 minutes old; otherwise the
  position is refused. Nothing is made up.
* Closing price: the stored ``close`` window price (about 20 minutes before kick-off).
* Result: $1 per winning share, minus the market's published taker fee
  (shares x rate x (p x (1 - p))^exponent) if a fee schedule was stored.
* Rows are append-only (migration 0010): nothing can be edited or deleted.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timedelta

from soren.db import repository as repo
from soren.http import Response
from soren.providers import polymarket as pm
from soren.telegram.look import _tz, esc

MAX_STAKE = 100
MIN_STAKE = 1
MAX_PER_DAY = 20
STALE = timedelta(minutes=30)
SYNTAX = re.compile(r"^(?P<team>.+?)\s+(?P<side>win|draw)\s+\$?(?P<stake>\d{1,6}(?:\.\d{1,2})?)$",
                    re.IGNORECASE)
USAGE = ("To open a paper position: /paper &lt;team&gt; win &lt;dollars&gt; or "
         "/paper &lt;team&gt; draw &lt;dollars&gt;, e.g. /paper Arsenal win 10 "
         f"(at most ${MAX_STAKE}). Paper only: no money is involved.")
NOTE = "Paper only: no money, no account, nothing placed on Polymarket."

FetchBook = Callable[[str], Response]


def parse(rest: str) -> tuple[str, str, float] | str:
    """(team query, 'win'|'draw', stake) or a reply explaining what is wrong."""
    m = SYNTAX.match(" ".join(rest.split()))
    if not m:
        return USAGE
    stake = float(m["stake"])
    if not MIN_STAKE <= stake <= MAX_STAKE:
        return f"The paper stake must be between ${MIN_STAKE} and ${MAX_STAKE}."
    return m["team"], m["side"].lower(), stake


def fee(fee_schedule, shares: float, price: float) -> float:
    """Polymarket's published taker fee for this market, 0 if none was stored."""
    if not isinstance(fee_schedule, dict):
        return 0.0
    try:
        rate = float(fee_schedule.get("rate"))
        exponent = float(fee_schedule.get("exponent", 1) or 1)
    except (TypeError, ValueError):
        return 0.0
    if not 0 <= rate < 1:
        return 0.0
    return round(shares * rate * (price * (1 - price)) ** exponent, 4)


def _next_fixture(conn, team: str, now: datetime) -> dict | None:
    return conn.execute(
        """select f.id, f.kickoff_utc, th.name as home, ta.name as away
           from soren.fixtures f
           join soren.teams th on th.id=f.home_team_id
           join soren.teams ta on ta.id=f.away_team_id
           where f.status='scheduled' and f.kickoff_utc > %s and (th.name=%s or ta.name=%s)
           order by f.kickoff_utc limit 1""", (now, team, team)).fetchone()


def _stored_quote(conn, market_ref: int, now: datetime) -> dict | None:
    return conn.execute(
        """select best_ask, ask_size, seen_at, snapshot_id from soren.polymarket_quotes
           where market_ref=%s and best_ask is not null and seen_at >= %s
           order by seen_at desc limit 1""", (market_ref, now - STALE)).fetchone()


def open_position(conn, user_id: int, team: str, side: str, stake: float,
                  fetch_book: FetchBook, now: datetime) -> str:
    """Open one paper position; returns the Telegram HTML reply."""
    count = conn.execute(
        "select count(*) as n from soren.paper_positions where user_id=%s and opened_at >= %s",
        (user_id, now - timedelta(days=1))).fetchone()["n"]
    if count >= MAX_PER_DAY:
        return esc(f"That is {MAX_PER_DAY} paper positions in the last 24 hours, the limit. "
                   "Try again later.")
    fx = _next_fixture(conn, team, now)
    if fx is None:
        return esc(f"{team} has no upcoming league match stored.")
    outcome = "draw" if side == "draw" else ("home" if fx["home"] == team else "away")
    match = f"{fx['home']} v {fx['away']}"
    market = conn.execute(
        """select id, token_yes, fee_schedule from soren.polymarket_markets
           where fixture_id=%s and outcome=%s order by first_seen_at desc limit 1""",
        (fx["id"], outcome)).fetchone()
    if market is None:
        return esc(f"No Polymarket market is linked to {match} yet. Markets are picked up "
                   "about a day before kick-off, so try again closer to the match.")

    price = size = seen = snap = None
    source = "live_book"
    try:
        resp = fetch_book(market["token_yes"])
        q = pm.book_quote(resp.json())
        if q["best_ask"] is not None and 0 < q["best_ask"] < 1:
            snap = repo.store_snapshot(conn, pm.PROVIDER, f"book:{market['token_yes']}",
                                       resp, resp.json())
            price, size, seen = q["best_ask"], q["ask_size"], resp.retrieved_at
    except Exception:   # a failed read falls back to a fresh stored price, or refuses
        price = None
    if price is None:
        row = _stored_quote(conn, market["id"], now)
        if row is None or not 0 < float(row["best_ask"]) < 1:
            return esc(f"I couldn't get a Polymarket price for {match} just now, and no "
                       "stored price is under 30 minutes old, so no position was opened.")
        price, size, seen = float(row["best_ask"]), row["ask_size"], row["seen_at"]
        snap, source = row["snapshot_id"], "stored_quote"

    shares = round(stake / price, 4)
    f = fee(market["fee_schedule"], shares, price)
    conn.execute(
        """insert into soren.paper_positions (user_id, fixture_id, outcome, market_ref,
             stake_usd, entry_price, entry_seen_at, entry_source, shares, fee_usd,
             snapshot_id, opened_at)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (user_id, fx["id"], outcome, market["id"], stake, price, seen, source, shares, f,
         snap, now))
    what = "draw" if outcome == "draw" else f"{team} to win"
    lines = ["<b>Paper position opened</b> ✅",
             esc(f"{match}: {what}, ${stake:g} at {price * 100:.1f}¢ "
                 f"= {shares:.2f} shares."),
             esc(f"If it happens: ${shares:.2f} back (profit ${shares - stake - f:.2f}"
                 + (f" after a ${f:.2f} fee" if f else "") + f"). If not: -${stake + f:.2f}.")]
    if source == "stored_quote":
        lines.append(esc(f"Price from Soren's stored copy at {seen:%H:%M} UTC (the live "
                         "read failed)."))
    if size is not None and float(size) < shares:
        lines.append(esc(f"Only {float(size):.0f} shares were offered at that price, so a "
                         "real order this size would probably have paid more."))
    lines += ["", f"<i>{esc(NOTE)}</i>"]
    return "\n".join(lines)


def positions(conn, user_id: int) -> list[dict]:
    """Every paper position of this user with what is known now (nothing is stored)."""
    rows = conn.execute(
        """select p.*, f.kickoff_utc, f.status as fixture_status,
                  th.name as home, ta.name as away,
                  r.outcome as result, r.home_goals, r.away_goals,
                  c.best_ask as close_ask, c.mid as close_mid
           from soren.paper_positions p
           join soren.fixtures f on f.id=p.fixture_id
           join soren.teams th on th.id=f.home_team_id
           join soren.teams ta on ta.id=f.away_team_id
           left join lateral (
               select r.* from soren.resolutions r where r.fixture_id=p.fixture_id
                 and not exists (select 1 from soren.resolutions r2 where r2.supersedes_id=r.id)
               order by r.resolved_at desc limit 1) r on true
           left join soren.polymarket_quotes c on c.market_ref=p.market_ref
                                               and c.window_name='close'
           where p.user_id=%s order by p.opened_at, p.id""", (user_id,)).fetchall()
    out = []
    for r in rows:
        stake, shares, f = float(r["stake_usd"]), float(r["shares"]), float(r["fee_usd"])
        entry = float(r["entry_price"])
        close = r["close_ask"] if r["close_ask"] is not None else r["close_mid"]
        d = {**r, "stake": stake, "entry": entry,
             "close": float(close) if close is not None else None,
             "beat_close": round((float(close) - entry) * 100, 1) if close is not None
             else None}
        if r["result"] in ("home", "draw", "away"):
            won = r["result"] == r["outcome"]
            d.update(state="won" if won else "lost",
                     pnl=round((shares if won else 0) - stake - f, 2))
        elif r["result"] is not None:
            d.update(state="void", pnl=0.0)
        else:
            d.update(state="open", pnl=None)
        out.append(d)
    return out


def _side(p: dict) -> str:
    if p["outcome"] == "draw":
        return "draw"
    return f"{p['home'] if p['outcome'] == 'home' else p['away']} win"


def _line(p: dict, tz) -> str:
    when = p["kickoff_utc"].astimezone(_tz(tz))
    base = (f"{when:%d %b} {p['home']} v {p['away']}: {_side(p)}, ${p['stake']:g} at "
            f"{p['entry'] * 100:.1f}¢")
    if p["state"] == "open":
        tail = f" (kick-off {when:%a %H:%M})"
    elif p["state"] == "void":
        tail = f" → {p['result']}, void, not counted"
    else:
        sign = "+" if p["pnl"] >= 0 else "-"
        tail = (f" → {p['home_goals']}-{p['away_goals']}, {p['state']} "
                f"{sign}${abs(p['pnl']):.2f}")
    if p["beat_close"] is not None:
        b = p["beat_close"]
        tail += (f"; beat the close by {b:.1f} pts" if b > 0 else
                 f"; {abs(b):.1f} pts worse than the close" if b < 0 else
                 "; same as the close")
    return esc(base + tail)


def render_open(conn, user_id: int, tz) -> str:
    ps = [p for p in positions(conn, user_id) if p["state"] == "open"]
    if not ps:
        return "No open paper positions.\n\n" + USAGE
    return "\n".join([f"<b>Open paper positions ({len(ps)})</b>",
                      *(f"• {_line(p, tz)}" for p in ps), "",
                      "All results: /papers", f"<i>{esc(NOTE)}</i>"])


SHOWN = 30


def default_fetch_book(token_id: str) -> Response:
    """One read of Polymarket's public order book (no account, no key)."""
    from soren.http import Budget
    client = pm.make_client(Budget(pm.PROVIDER, 1), max_attempts=1, timeout=10.0)
    return client.get(f"{pm.CLOB}/book", params={"token_id": token_id})


def render_all(conn, user_id: int, tz) -> str:
    ps = positions(conn, user_id)
    if not ps:
        return "No paper positions yet.\n\n" + USAGE
    done = [p for p in ps if p["state"] in ("won", "lost")]
    lines = [f"<b>All paper positions ({len(ps)})</b>"]
    if done:
        staked = sum(p["stake"] for p in done)
        pnl = sum(p["pnl"] for p in done)
        won = sum(p["state"] == "won" for p in done)
        beats = [p["beat_close"] for p in done if p["beat_close"] is not None]
        lines.append(esc(f"Settled: {len(done)}, won {won}. Staked ${staked:.2f}, "
                         f"result {'+' if pnl >= 0 else '-'}${abs(pnl):.2f} "
                         f"({pnl / staked:+.1%})."))
        if beats:
            lines.append(esc(f"Against the closing price: {sum(b > 0 for b in beats)} of "
                             f"{len(beats)} beat it, average {sum(beats) / len(beats):+.1f} pts."))
    shown = ps[-SHOWN:]
    if len(ps) > SHOWN:
        lines += ["", esc(f"Latest {SHOWN} shown; the totals above count all {len(ps)}.")]
    lines += ["", *(f"• {_line(p, tz)}" for p in shown), "",
              esc("Every position is counted, losses included. The database refuses any "
                  "edit or deletion."), f"<i>{esc(NOTE)}</i>"]
    return "\n".join(lines)
