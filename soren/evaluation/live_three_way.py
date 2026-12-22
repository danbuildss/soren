"""Live calls: Soren vs Polymarket vs the bookmaker, match by match (D-016, D-023).

For every resolved match with a live Soren forecast, the chance each gave to what
happened:
  * Soren: the headline model's last live forecast before kick-off;
  * Polymarket: the stored price nearest kick-off (window ``close``, else ``t1h``,
    else ``t3h``), the three outcome prices rescaled to add up to 1;
  * Bookmaker: Pinnacle closing odds with the margin removed (football-data.co.uk); when
    the file has no Pinnacle prices (the 2026-27 file had none as of 2026-12-22), the
    average closing odds across bookmakers, margin removed.
Log loss is compared only over matches that have all three, so the comparison is fair.
Measurement only; nothing here is advice.
"""

from __future__ import annotations

import math
from datetime import date

OUTCOMES = ("home", "draw", "away")
WINDOWS = ("close", "t1h", "t3h")
HEADLINE = ("dixon-coles", "elo", "league-frequency")


def load(conn, competition: str, since: date | None = None) -> list[dict]:
    rows = conn.execute(
        """select f.id, f.kickoff_utc, th.name as home, ta.name as away,
                  r.home_goals, r.away_goals, r.outcome
           from soren.resolutions r
           join soren.fixtures f on f.id=r.fixture_id
           join soren.teams th on th.id=f.home_team_id
           join soren.teams ta on ta.id=f.away_team_id
           where f.competition_code=%s and (%s::date is null or f.kickoff_date >= %s::date)
             and not exists (select 1 from soren.resolutions r2 where r2.supersedes_id=r.id)
             and exists (select 1 from soren.forecasts c where c.fixture_id=f.id
                         and c.kind='live')
           order by f.kickoff_utc, f.id""", (competition, since, since)).fetchall()
    ids = [r["id"] for r in rows]
    if not ids:
        return []
    soren: dict[int, dict] = {}
    for r in conn.execute(
            """select distinct on (c.fixture_id, mv.family) c.fixture_id, mv.family,
                      c.p_home, c.p_draw, c.p_away, c.abstained
               from soren.forecasts c join soren.model_versions mv on mv.id=c.model_version_id
               where c.fixture_id = any(%s) and c.kind='live'
               order by c.fixture_id, mv.family, c.revision desc""", (ids,)):
        if not r["abstained"] and r["p_home"] is not None:
            soren.setdefault(r["fixture_id"], {})[r["family"]] = r
    pm: dict[int, dict] = {}
    for r in conn.execute(
            """select distinct on (q.fixture_id, m.outcome, q.window_name) q.fixture_id,
                      m.outcome, q.window_name, coalesce(q.mid, q.last_trade) as price
               from soren.polymarket_quotes q
               join soren.polymarket_markets m on m.id=q.market_ref
               where q.fixture_id = any(%s)
               order by q.fixture_id, m.outcome, q.window_name, q.seen_at desc""", (ids,)):
        if r["price"] is not None:
            pm.setdefault(r["fixture_id"], {}).setdefault(r["window_name"], {})[
                r["outcome"]] = float(r["price"])
    book = {r["fixture_id"]: r for r in conn.execute(
        """select distinct on (fixture_id) fixture_id, source, p_home, p_draw, p_away
           from soren.market_odds
           where fixture_id = any(%s) and source in ('pinnacle_closing', 'average_closing')
           order by fixture_id, (source = 'pinnacle_closing') desc""", (ids,))}
    out = []
    for r in rows:
        fid, o = r["id"], r["outcome"]
        fams = soren.get(fid, {})
        fam = next((f for f in HEADLINE if f in fams), None)
        s = float(fams[fam][f"p_{o}"]) if fam else None
        p = None
        for w in WINDOWS:
            prices = pm.get(fid, {}).get(w, {})
            if all(k in prices for k in OUTCOMES) and sum(prices.values()) > 0:
                p = prices[o] / sum(prices[k] for k in OUTCOMES)
                break
        b = float(book[fid][f"p_{o}"]) if fid in book else None
        out.append({**r, "soren": s, "soren_model": fam, "polymarket": p, "bookmaker": b,
                    "book_source": book[fid]["source"] if fid in book else None})
    return out


def _ll(p: float) -> float:
    return -math.log(max(p, 1e-6))


def render(rows: list[dict], competition: str, as_of) -> str:
    L = [f"# Live calls: Soren vs Polymarket vs bookmaker — {competition}", "",
         f"_As of {as_of:%Y-%m-%d %H:%M} UTC. Chance each gave to what actually happened. "
         "Polymarket: last stored price before kick-off, rescaled to add up to 100%. "
         "Bookmaker: Pinnacle closing odds, else the average closing odds across "
         "bookmakers, margin removed. Measurement only._", ""]
    if not rows:
        return "\n".join([*L, "No resolved live calls yet."])
    full = [r for r in rows if None not in (r["soren"], r["polymarket"], r["bookmaker"])]
    L += ["| Measure | Soren | Polymarket | Bookmaker |", "|---|--:|--:|--:|"]
    if full:
        n = len(full)
        for name, f in (("Log loss (lower is better)", _ll), ("Average chance to result",
                                                               lambda p: p)):
            vals = [sum(f(r[k]) for r in full) / n for k in ("soren", "polymarket",
                                                             "bookmaker")]
            fmt = (lambda v: f"{v:.4f}") if f is _ll else (lambda v: f"{v:.0%}")
            L.append(f"| {name} | {' | '.join(fmt(v) for v in vals)} |")
        srcs = sorted({r["book_source"] for r in full})
        L += ["", f"Over {n} matches with all three prices "
                  f"(of {len(rows)} resolved live calls). Bookmaker prices used: "
                  f"{', '.join(srcs)}. Small samples swing a lot."]
    else:
        L.append("| (no match has all three prices yet) | | | |")
    L += ["", "| Date | Match | Score | Result | Soren | Polymarket | Bookmaker |",
          "|---|---|---|---|--:|--:|--:|"]

    def pc(v):
        return "–" if v is None else f"{v:.0%}"

    for r in rows:
        L.append(f"| {r['kickoff_utc']:%d %b} | {r['home']} v {r['away']} | "
                 f"{r['home_goals']}-{r['away_goals']} | {r['outcome']} | {pc(r['soren'])} | "
                 f"{pc(r['polymarket'])} | {pc(r['bookmaker'])} |")
    return "\n".join(L)
